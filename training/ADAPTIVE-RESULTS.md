# Contagem adaptativa de agachamento em clipe (2026-12-14)

Problema: limiares absolutos 155/105 contam 0 quando a amplitude observada
do joelho é comprimida por ângulo de câmera (frontal) — VHM sintético tem
máximo 138,2° em pé; vídeo frontal real também não atinge 155° no fundo
exigido. Solução: duas passagens no clipe importado, limiares dos percentis
do próprio vídeo (p2/p90, fundo = min(112, lo+0,30·range), em pé =
clamp(lo+0,65·range, 110, 155), range ≥ 25°, separação ≥ 12°).
Live mantém absoluto. Modelo sintético de fase continua não embarcado.

## Métricas
- VHM Squat (CC BY 4.0), sequências de 10 ciclos alinhados, grid no val:
  adaptativo MAE 0,0 no val e no test (10/10 em 6 sequências cada);
  absoluto MAE 10,0 (conta 0). Ruído gaussiano 2°/4° no ângulo: MAE 0,0.
  Amplitude comprimida ×0,7: 10/10; ×0,55: 1/6 sequências exatas.
- Vídeos reais Pexels (licença livre), pose MediaPipe, contagem manual por
  folha de contato: 5025965 GT7 adaptativo 8 absoluto 7; 5034562 GT3 3/3;
  6326821 frontal GT2 1/0; 8026543 GT3 3/2; 8837221 GT5 5/4.
  MAE adaptativo 0,4 vs absoluto 0,8. 6892968 excluído: pernas fora do quadro.
- Datasets: Exercise Detection CC0 sustenta 155/105 em vista lateral real;
  Squat Exercise Pose licença conflitante, só estatística, sem treino.

## Limites honestos
GT Pexels é contagem manual de 1 anotador em 5 vídeos, não M0. Frontal
lento com pausa no fundo (6326821) ainda subconta. Validação M0 no box
(50 reps, 2 anotadores, gate ≥95%) continua obrigatória antes de afirmar
precisão. Scripts: evaluate_hybrid.py, extract_pexels.py (dados fora do Git).
