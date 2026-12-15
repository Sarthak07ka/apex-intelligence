# Blinded overtake validation protocol

The unit is a complete ten-second race window. The detector under study in this checkpoint is the provider candidate channel. Each window is classified by whether at least one provider candidate appears in it, then sampled from both strata. A candidate-free window remains unlabelled until an independent reviewer inspects it. Multiple passes can occur in one window, so weighted window accuracy does not estimate individual-event accuracy.

```sh
.venv/bin/python -m research.adjudication sample --races 2023-1 2023-2 2023-3 2023-4 2023-5 2023-6 --seed 20261214 --per-stratum 40 --out research/data/adjudication_20261214
.venv/bin/python -m research.adjudication score research/data/adjudication_20261214/blinded_review.json research/data/adjudication_20261214/private_sampling_key.json
```

Give reviewers only the blinded file. Retain the private sampling key separately. Review official or authorized complete footage and timing around the cutoff. A positive requires at least one sustained genuine racing-position pass completed inside the window. Exclude pit-cycle, retirement, temporary reversed, lapped-car and safety-car exchanges. Use unresolved for insufficient visibility or conflicting evidence. Cite the independent evidence URL and record a reason and relevant timestamps with each decision. Two reviewers should adjudicate disagreements before labels are given to the prediction team.

The first packet contains 80 windows across six races. At creation 0 of 80 have been independently reviewed. Both precision and recall are null. Scoring returns stratified weighted point estimates only when every row is resolved with an evidence reference. A URL presence check cannot verify independence or evidence quality. Race-level sample uncertainty, adjudicator agreement, individual pass matching and location errors remain separate validation gates.
