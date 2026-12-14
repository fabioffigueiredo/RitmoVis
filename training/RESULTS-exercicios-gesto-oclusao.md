# Exercícios, gesto de mão e oclusão (2026-12-14)

Avaliação offline. Não afirma precisão: validação real é M0 no box
(50 reps, 2 anotadores, gate >=95%). Licenças: Exercise Detection CC0,
VHM Fitness Motion CC BY 4.0 (Minh Hoang, sintético), vídeos Pexels License.

## Outros exercícios (contador adaptativo causal, janela 12 s)
- VHM test n=60/classe, GT=5: push-up inclinado, lunge e squat MAE 0,0,
  100% exato, mesmo ruído 6 graus e dropout 10%. Limiar fixo clássico
  conta 0 (cotovelo inclinado máx. ~133,5 graus, joelho lunge ~132).
- Exercise Detection (silver GT manual): push 21±1 -> adaptativo 24,
  fixo 19; pull 20 -> 19/20.
- Pexels reais, 6 séries válidas: MAE adaptativo 1,0; fixo 4,3.
  Push frontal 6/6, inclinado longe/escuro 12/12, pull-up 7/7,
  lunge frontal 5/8 (pior; orientar câmera lateral).
- Push-up e pull-up viáveis já com adaptativo puro, sem clamp.
  Lunge viável com ressalva. Deadlift: fixo quadril <100/>155, 3/3 em
  vídeos de 1 rep, falta série real. Burpee não validado (sem reps nos
  candidatos; adaptativo inventou reps em balanço): precisa máquina de
  fases e vídeo do box.

## Gesto: palma aberta inicia, punho fechado encerra
- Pose sozinho NÃO distingue palma/punho: openness mediano 0,277 (palma)
  vs 0,290 (punho) em squat real; só 1,2% das palmas atingem limiar.
- Regra: levantada se (ombro-punho)/torso >= 0,35 (margem 0,25 deu stops
  espúrios; 0,35 deu 0 disparos em 6 vídeos/103 s), hold 0,7 s, cooldown,
  re-arm abaixando a mão.
- Palma/punho via MediaPipe Gesture Recognizer (Open_Palm/Closed_Fist)
  em crop do punho, só quando levantada; custo sob demanda ~zero.
  Verdadeiro-positivo em vídeo real ainda desconhecido: validar com
  10-20 clipes próprios no framing do app.

## Oclusão / não perder o atleta
- Dropout sintético 1.253 trials: reset imediato 39,6% exato; hold 2,5 s
  90,3%; Kalman conservador + hold 91,6%, 0 falsas. Interpolação = hold
  (ganho zero). Rep inteira atrás do oclusor é irrecuperável (0-9%).
- Vídeo mascarado: problema real é landmark lixo aceito (erro p90 27
  graus). Gate de qualidade (centroide + salto de ângulo) leva 12/20 ->
  14/20 exato, falsas 12 -> 5.
- Reaquisição: candidato mais próximo do último centroide, gate 1 tronco
  aceita >=99% do atleta até 2 s; troca simulada 4-11% vs 100% sem gate.
  Predição velocidade-constante piora (centroide inverte no ciclo).
- Parâmetros no código: hold 3,0 s com gate, sem interpolação, UI deve
  sinalizar ocluído/pausado.
