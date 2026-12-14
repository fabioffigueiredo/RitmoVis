# RitmoVis — experimento de fase/contagem com datasets públicos

Data: 2026-12-14. Sem credenciais (API direta do Kaggle), sem dados pessoais.
Dados brutos em `../data/raw/` (**não commitar**, 448 MB). Este diretório não
faz parte do repo `../repo/` (que permaneceu limpo).

## Datasets baixados

| Dataset | Licença (metadata Kaggle) | Zip | SHA-256 (prefixo) | Conteúdo usado |
|---|---|---|---|---|
| `mrigaankjaswal/exercise-detection-dataset` | CC0 Public Domain | 1,4 MB | `099c8ce1…` | `exercise_angles.csv`, 31.033 frames |
| `minhhong552/vhm-fitness-motion-60k-synthetic-rgb-and-pose` | CC BY 4.0 (código Apache-2.0) | 370 MB | `24e45f10…` | só CSV/pose/docs extraídos; RGB/vídeo ficam no zip |
| `thashmiladewmini/squat-exercise-pose-dataset` | **conflitante** (abaixo) | 2,3 MB | `ba9c5a59…` | só inspeção/sanity; **não treinou modelo** |

Atribuição VHM: Minh Hoang, *VHM Fitness Motion: Synthetic RGB & Pose*,
v1.0.0, 2026, procedural simulation dataset (CC BY 4.0).

### Conflito de licença — squat-exercise-pose
`licenseName` da API e o README interno dizem **CC BY-SA 4.0**; a descrição da
página diz "License: CC BY 4.0". Tratamento adotado: vale a mais restritiva
(CC BY-SA 4.0, share-alike). Por isso ele **não** foi usado para treinar modelo
destinado ao produto, nem deve ser redistribuído junto ao app sem decisão
jurídica consciente. Uso aqui foi só leitura local de estatísticas agregadas.

## Schemas e subsets de agachamento

**Exercise Detection (CC0)** — 31.033 linhas, 1 bloco contíguo por exercício,
sem ID de vídeo/pessoa: Jumping Jacks 5.209, **Squats 4.997**, Push Ups 9.764,
Pull ups 6.659, Russian twists 4.404. Colunas: `Side` (sempre `left`),
ângulos shoulder/elbow/hip/knee/ankle e `*_Ground_Angle` (na prática binário
90/−90, provável bug de codificação). Ângulos perto de 0 são outliers de
detecção. Sem rótulo de fase/contagem. Squats: joelho médio 129,8°.

**VHM Synthetic (CC BY)** — 60.000 frames, 1.200 clipes de 50 frames (1 ciclo
por clipe, fase inicial aleatória), 120 identidades virtuais, split por
identidade 70/15/15. Squat: 20.000 frames / 400 clipes (train 280, val 60,
test 60). `frames.csv` traz landmarks 2D COCO-17, ângulos 3D e metadados de
geração (`cycle_phase`, `flexion_signal`) que **não** podem ser features.
É simulação procedural: sem pessoas, fundo, oclusão ou ruído de detector reais.

**Squat Exercise Pose (BY-SA?)** — 47.442 linhas = 7.907 frames originais
(15 vídeos `co1..co15.mp4`, label 0 "correct", extraídos de YouTube via
MediaPipe) × 6 labels, onde 1–5 são perturbações sintéticas do mesmo frame
(shallow/lean/knees-in/heels/asymmetric). Ângulos impossíveis existem
(joelho −10° a 196°) por artefato da perturbação. Split aleatório vazaria o
mesmo frame entre treino/teste; split válido teria de agrupar por
`video_file`. Labels são de "forma", fora do escopo do RitmoVis. Label 0:
joelho médio 65,9° — definição/escala muito diferente dos outros dois.

## Método

Treino principal só no VHM squat, splits oficiais por identidade.
Fase derivada dos metadados de geração **apenas como rótulo**:
`bottom` se flexion ≥ 0,85; `standing` se flexion ≤ 0,15; senão
`descending`/`ascending` pelo lado do ciclo (classes ~balanceadas).
Features (13) computáveis de landmarks 2D como no app: ângulos 2D de
joelho/quadril, tilt de tronco 2D, razões de altura/projeção normalizadas e
deltas causais suavizados (janela 3). Modelos: regressão logística
multinomial (com e sem augmentation de ruído gaussiano σ=0,005/0,01 nos
landmarks do treino), RandomForest pequena (60 árvores, profundidade 8) e
baselines de threshold de joelho: fixo do app (bottom 105° / standing 155°,
de `SquatCounterCore.swift`) e calibrado por grid no treino (85° / 122,5°),
usando sinal do delta para descer/subir.
Contagem: GT = 1 ciclo/clipe. Como o clipe começa em fase aleatória, a
máquina de estados linear subconta por construção; a métrica justa é
episódios de `bottom` circulares (e versão com debounce: funde gaps ≤3
frames, descarta episódios <3). Detalhes em `results.json`.

## Resultados (VHM squat, test = 60 clipes / 3.000 frames, identidades novas)

| Modelo | macro-F1 fase (val) | macro-F1 fase (test) | episódios bottom exatos | c/ debounce | state-machine linear exata |
|---|---|---|---|---|---|
| Threshold app 105/155 | 0,347 | 0,350 | 60/60 | 60/60 | 0/60 |
| Threshold calibrado 85/122,5 | 0,877 | 0,880 | 60/60 | 59/60 | 14/60 |
| Logística (aug. ruído) | 0,930 | 0,930 | 60/60 | 60/60 | 16/60 |
| Logística (só limpo) | 0,958 | 0,960 | 56/60 | 60/60 | 16/60 |
| RandomForest | 0,971 | 0,969 | 60/60 | 60/60 | 15/60 |

Robustez a jitter de landmark no test (macro-F1 / episódios c/ debounce):
σ=0,005 → logística-aug 0,913/0,983, RF 0,911/0,967, threshold 0,862/0,967,
logística-limpa **0,104/0,000** (colapsa: deltas limpos têm escala minúscula).
σ=0,01 → 0,857/0,933, 0,850/0,950, 0,780/0,950. σ=0,02 → 0,713/0,900,
0,726/0,883, 0,626/0,850. Sem debounce a contagem fragmenta muito antes da
fase degradar — debounce é obrigatório com pose real ruidosa.

## Leitura honesta / limites

1. **O threshold do app nunca conta no VHM**: joelho 2D em `standing` vai só
   até 138,2° (média do pico por clipe 133,9°), abaixo dos 155° exigidos;
   0% dos frames de test ≥155°. Mas isso diz mais do gerador (pose "em pé"
   já flexionada, joelho 3D médio 124°) do que do app: nos dados reais do
   Exercise Detection, 51% dos frames de squat estão ≥155°. **Não baixar o
   threshold do app com base no VHM.**
2. As escalas de ângulo entre datasets são incompatíveis (joelho médio em
   squat: VHM 101,6° 2D, Exercise 129,8°, SquatPose label0 65,9°; fração
   abaixo de 105°: 57% / 30% / 73%). Threshold calibrado num dataset não
   transfere; episódios de bottom sem GT nos outros datasets estão em
   `results.json` só como sanity de distribuição.
3. F1 ≈ 0,93–0,97 é **domínio sintético**: landmarks perfeitos, um avatar,
   câmera fixa, ciclo único. Não é evidência de precisão em pessoas reais,
   nem substitui o protocolo M0 de anotação do repo.
4. Gate squat-vs-resto no Exercise Detection (split bloqueado 70/30 dentro
   de cada bloco, otimista por provável vazamento de fonte/pessoa):
   acurácia 0,862, F1 de squat só **0,292** — ângulos isolados por frame não
   separam squat de forma confiável nesse dataset.
5. O que transfere como engenharia: (a) augmentation de jitter + deltas
   suavizados são essenciais; (b) debounce na contagem; (c) modelo logístico
   de 13 features cabe em JSON de 2,8 KB (`logistic_phase_model.json`) e
   poderia rodar no aparelho — mas coeficientes são do domínio sintético,
   **não embarcar** sem validação em dados reais anotados.

## Arquivos

- `download_datasets.sh` — baixa os 3 zips + metadados, sem credenciais.
- `train_phase_count.py` — inspeção, treino, avaliação, robustez, sanity.
- `results.json` — métricas completas (confusões, por fase, ruído, cross-dataset).
- `test_per_clip_counts.csv` — contagem por clipe de test, por modelo.
- `logistic_phase_model.json` — coeficientes (sintético; não embarcar).
- `random_forest_phase_model.pkl` — RF de comparação (2,8 MB; não versionar).
- `.venv/` — ambiente local (scikit-learn 1.10, pandas 3.1, numpy 2.5).

Reproduzir: `bash download_datasets.sh && python3 -m venv .venv &&
.venv/bin/pip install scikit-learn pandas numpy &&
.venv/bin/python train_phase_count.py`
