# Cora — design (v1)

> Nome provisório ("Cora", de coração). Pode trocar.
> Data: 2026-12-22. Autor: Erico, com Claude.
> **Aviso importante:** projeto **educacional e de portfólio**. Não é dispositivo médico,
> não serve para diagnóstico nem para decisão clínica. Vai escrito na tela e no README.

## 1. Intenção e o porquê
Construir, e **dominar**, a técnica moderna de ML de **sequências com atenção (transformers)**,
através de um projeto que seja ao mesmo tempo **divertido, inovador e forte de portfólio** — e
onde a **LinkIt seja protagonista**, não acessório.

A ideia-eixo: um **motor de ML de sequências reaproveitável** (treina no PC/Colab/Antigravity) +
a **LinkIt como a cara interativa dele** — um "osciloscópio com IA" que desenha o sinal correndo
na tela de toque e classifica ao vivo. O mesmo motor **re-aponta** para outros domínios só trocando
o dataset.

Primeiro domínio: **ECG (batimentos cardíacos)** — classificar cada batimento como
**normal vs. alterado** (ex.: arritmias como PVC), com dados públicos (MIT-BIH/PhysioNet).

Por que ECG primeiro: dados clássicos e abertos; fica lindo e "aparelho de verdade" na tela;
e **generaliza direto** para a lista do Erico, porque ECG, EEG, áudio e séries financeiras são
todos **sequências 1D no tempo** — mesmo motor, datasets diferentes.

## 2. Objetivos
- Um **pipeline de treino reaproveitável** (Colab/Antigravity) que treina um classificador de
  sequência 1D baseado em **atenção**, começando por ECG.
- Uma etapa de **destilação/compressão** que gera um modelo **pequeno** para a borda.
- A **LinkIt como visualizador interativo ao vivo**: onda correndo + classe + confiança, com
  **interação por toque** (pausar, inspecionar um trecho, trocar de canal).
- **Separação limpa** de modo que trocar o dataset (EEG/áudio/finanças) reuse o mesmo código.
- As duas frentes (ML e aparelho) **andam juntas**, conversando por uma interface definida
  (HTTP/JSON, o mesmo padrão já testado no projeto vigia).

## 3. Não-objetivos
- Não é diagnóstico médico nem produto clínico (anti-objetivo: parecer que é).
- Não rodar o transformer "grandão" na placa (ela não aguenta; roda só o destilado).
- Não depender de hardware caro para a primeira versão.

## 4. Anti-objetivos (o que seria fracasso mesmo "funcionando")
- Dar a entender que serve para decisão de saúde real.
- Amarrar o código tanto ao ECG que não dê para re-apontar a outro domínio.
- Travar/brickar a LinkIt ao mexer na tela (ver restrições).

## 5. Restrições
- **Hardware LinkIt**: MT7688AN 580 MHz, 128 MB RAM, sem FPU/GPU, OpenWrt, Python 2.7 na placa.
  → modelo grande é impossível na placa; modelo destilado pequeno é viável.
- **Tela**: hoje só o binário `aegis_tft` (caixa-preta) desenha no ST7793 (bit-bang via /dev/mem).
  Desenhar interface autoral = reescrever driver = **arriscado** (pode travar), só com console
  serial à mão e o Erico presente. O **toque é legível** com risco zero (lendo `/tmp/aegis_tft.cur`).
- **Não** dar factory reset nem segurar botão Wi-Fi (apaga o Aegis). Aegis atual segue recuperável.
- **Colab/AI Pro**: horas de A100 limitadas (~22–37 h/mês) — treino precisa ser enxuto.

## 6. Abordagens consideradas
- **A) Placa só mostra; PC/Colab faz toda a inferência e transmite o resultado.**
  Simples, seguro, demo funcionando rápido. Porém a placa fica "burra" (só tela).
- **B) Destilar o modelo e rodar a inferência NA placa (edge/TinyML).**
  Inovador, placa 100%. Mais difícil e incerto (caber + velocidade + tela).
- **C) [ESCOLHIDA] Faseado: começa como A (baseline rápido e seguro) e evolui para B
  (on-device destilado) como fase própria.** Pega o melhor dos dois e tira o risco do caminho.

Motivo da escolha: o Erico quer as duas frentes andando juntas e quer a placa no talo, mas sem
paralisar no risco. Fasear entrega algo que funciona cedo e constrói rumo ao "uau" on-device.

## 7. Como vai ser feito (plano faseado)
- **Fase 0 — Dados + baseline (Colab).** Carregar MIT-BIH, recortar batimentos, baseline simples
  (ex.: 1D-CNN ou modelo leve) que classifica normal vs. alterado com acurácia medida. Definir a
  **interface do sinal e dos rótulos** (o contrato que a placa vai consumir).
- **Fase 1 — Aparelho visualizador.** A LinkIt mostra um ECG **reproduzido** correndo + a classe
  **transmitida do PC** (padrão HTTP/JSON do vigia). Toque para pausar/inspecionar.
  Tela: começar reaproveitando o renderizador existente / simples; autoral fica para depois.
- **Fase 2 — Transformer + destilação.** Trocar o modelo por um **baseado em atenção**, destilar
  para um **modelo pequeno**, e rodar a inferência **na própria LinkIt** (edge). Aqui entra o
  ângulo de pesquisa (on-device learning).
- **Fase 3 — Adaptabilidade.** Re-apontar o pipeline para um **2º domínio** (ex.: EEG/fases do
  sono) para provar que o motor generaliza. Depois: áudio, finanças.
- **Opcional (hardware):** sensor **AD8232** para ler ECG real do próprio corpo — compra barata +
  ligação, só com o Erico presente.

## 8. Interface entre as frentes
PC/Colab ⇄ LinkIt por **HTTP/JSON**, reusando o padrão já construído e testado no vigia
(servidor leve, rotas de estado/predição, página que a placa consome). Contrato mínimo:
sequência do sinal (janela), predição {classe, confiança}, e eventos de toque.

## 9. O que fica a cargo de quem for implementar
- Arquitetura exata dos modelos (baseline e transformer) e hiperparâmetros.
- Pré-processamento do MIT-BIH (filtros, normalização, recorte de batimento, divisão treino/val).
- Método de destilação (knowledge distillation, quantização, ou modelo-aluno pequeno direto).
- Decisão final do mecanismo de desenho na tela (reuso vs. renderizador novo) na Fase 1/2.

## 10. Decisões em aberto para o Erico
1. Nome do projeto (fica "Cora" por enquanto).
2. Ler ECG **real** com sensor (AD8232) em algum momento, ou só reproduzir gravações? (não trava o início)
3. Depois do ECG, qual 2º domínio para provar adaptação: EEG (sono), áudio (gênero) ou finanças?
