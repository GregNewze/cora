"""Leva o Cora para a LinkIt (só em /tmp: nada vai para a flash; reiniciar a placa volta ao Aegis).

  python -m cora.deploy_board instalar     envia cora_app + gravações (devagar) e liga na tela
  python -m cora.deploy_board sonda        roda a sonda de toque (mostra a leitura crua)
  python -m cora.deploy_board status       mostra se está rodando e o log
  python -m cora.deploy_board aegis        para o Cora e devolve a tela ao aegis_tft
  python -m cora.deploy_board cmd toque    manda um comando ao app (toque, segura, pac 200, vel 2)
  python -m cora.deploy_board foto a.png   salva o que está na tela agora

Placa e chave: variáveis CORA_HOST (padrão root@192.168.1.3) e CORA_KEY (padrão ~/.ssh/aegis_linkit).
"""
import glob
import os
import subprocess
import sys
import time

HOST = os.environ.get("CORA_HOST", "root@192.168.1.3")
KEY = os.path.expanduser(os.environ.get("CORA_KEY", "~/.ssh/aegis_linkit"))
OPTS = ["-i", KEY, "-o", "ConnectTimeout=6", "-o", "BatchMode=yes",
        "-o", "KexAlgorithms=diffie-hellman-group14-sha1", "-o", "HostKeyAlgorithms=ssh-rsa",
        "-o", "PubkeyAcceptedAlgorithms=ssh-rsa", "-o", "Ciphers=aes128-ctr", "-o", "MACs=hmac-sha1"]
RATE = 100 * 1024          # bytes/s: devagar de propósito (o Wi-Fi da placa travou sob carga alta)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ssh(cmd, timeout=60):
    r = subprocess.run(["ssh", *OPTS, HOST, cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout + r.stderr).strip()


def upload(local, remote):
    data = open(local, "rb").read()
    p = subprocess.Popen(["ssh", *OPTS, HOST, f"cat > {remote}"], stdin=subprocess.PIPE)
    chunk = 8192
    t0 = time.time()
    for i in range(0, len(data), chunk):
        p.stdin.write(data[i:i + chunk])
        p.stdin.flush()
        ahead = (i + chunk) / RATE - (time.time() - t0)
        if ahead > 0:
            time.sleep(ahead)
    p.stdin.close()
    if p.wait(timeout=60) != 0:
        raise SystemExit(f"falhou ao enviar {local}")
    print(f"  enviado {os.path.basename(local)} ({len(data) // 1024} KB)")


def instalar():
    print(ssh("mkdir -p /tmp/cora; killall cora_app cora_tft 2>/dev/null; echo ok"))
    upload(os.path.join(ROOT, "board", "cora_app"), "/tmp/cora_app")
    for f in sorted(glob.glob(os.path.join(ROOT, "board", "dados", "*.bin"))):
        upload(f, "/tmp/cora/" + os.path.basename(f))
    print(ssh("chmod +x /tmp/cora_app; killall aegis_tft 2>/dev/null; sleep 1; "
              "(/tmp/cora_app </dev/null >/tmp/cora_app.log 2>&1 &); sleep 4; cat /tmp/cora_app.log"))


def comando(texto):
    ssh(f"echo '{texto}' > /tmp/cora.cmd")


def foto(saida):
    """Pede ao app um retrato do framebuffer (o mesmo que está na tela) e converte para PNG."""
    from PIL import Image
    import io
    comando("foto /tmp/cora_foto.ppm")
    time.sleep(1.5)
    r = subprocess.run(["ssh", *OPTS, HOST, "cat /tmp/cora_foto.ppm && rm /tmp/cora_foto.ppm"],
                       capture_output=True, timeout=60)
    if not r.stdout.startswith(b"P6"):
        raise SystemExit("o app não respondeu (está rodando?)")
    Image.open(io.BytesIO(r.stdout)).save(saida)
    print(f"salvo {saida}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "instalar":
        instalar()
    elif cmd == "sonda":
        print(ssh("killall cora_app aegis_tft 2>/dev/null; sleep 1; "
                  "(/tmp/cora_app --touch-probe </dev/null >/tmp/cora_probe.log 2>&1 &); echo sonda ligada"))
    elif cmd == "status":
        print(ssh("ps | grep -v grep | grep -E 'cora|aegis'; echo ---; tail -5 /tmp/cora_app.log; "
                  "tail -15 /tmp/cora_probe.log 2>/dev/null; uptime"))
    elif cmd == "aegis":
        print(ssh("killall cora_app 2>/dev/null; sleep 1; "
                  "(/root/aegis/aegis_tft </dev/null >/tmp/aegis_tft.log 2>&1 &); echo aegis_tft religado"))
    elif cmd == "cmd" and len(sys.argv) > 2:
        comando(" ".join(sys.argv[2:]))
    elif cmd == "foto":
        foto(sys.argv[2] if len(sys.argv) > 2 else "cora.png")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
