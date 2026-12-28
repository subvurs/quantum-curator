# Opportunity gate backtest — Corpus A: 2026-12-28 manifest (Q-day topics only)

Pre-registration 2026-12-28.0. 4142 articles over 249 days (35.6 weeks).

* GAP fires: 0 (suppressed by supply: 0)
* COLLISION fires: 47 (echoes within dedup window: 3; echo-hinted: 21)
* total: 47 = 1.32 / week → acceptance band 5–40: **OUTSIDE_BAND**

Verdict column is for the human judge: OPPORTUNITY / KNOWN / NOISE, judged as
"would I have wanted this flagged that week", not "did it pan out".

Echo hint (information only, not a filter): the pair shares ≥ 3 concept terms or its
overall cosine ≥ 0.35 — on Corpus A that marked one story told twice (paper + its
write-up, vendor blog + press release). Judge those too; they are listed last.

| # | Fired | Trigger | Echo hint | Articles (date · source · kind · title) | Evidence | Verdict |
|---|---|---|---|---|---|---|
| 1 | 2026-07-06 | COLLISION |  | 2026-07-01 · arXiv Quantum Physics · research · Quantum-Informed Portfolio Selection: An End-to-End Pipeline Validated on Trapped-Ion Hardware with Real Marke<br>2026-07-06 · The Quantum Insider · press · Hybrid Quantum Algorithm Improves Portfolio Optimization on Trapped-Ion Quantum Computer | rare pair financial + portfolio (baseline 1 docs/180 d); pair cosine 0.155; shared: financial, portfolio |  |
| 2 | 2026-07-11 | COLLISION |  | 2026-06-30 · arXiv Quantum Physics · research · Electrons on Helium and Entangled Quantum Sensors for Particle Physics<br>2026-07-11 · Quantum Computing Report · press · EeroQ Validates CMOS-Controlled Electron Shuttling on Superfluid Helium for All-to-All Qubit Routing | rare pair electrons + helium (baseline 0 docs/180 d); pair cosine 0.197; shared: electrons, helium |  |
| 3 | 2026-08-28 | COLLISION |  | 2026-08-25 · arXiv Quantum Physics · research · Real-time decoder for a MegaQuOp quantum computer using a single CPU<br>2026-08-28 · Quantum Computing Report · press · IonQ Demonstrates Real-Time QEC Decoding at MegaQuOp Scale on a Single Apple M4 Max CPU | rare pair cpu + megaquop (baseline 0 docs/180 d); pair cosine 0.347; shared: cpu, megaquop |  |
| 4 | 2026-09-20 | COLLISION |  | 2026-09-15 · arXiv Quantum Physics · research · Probabilistic Error Cancellation for Single-Mode Gottesman-Kitaev-Preskill Codes<br>2026-09-20 · Quantum Computing Report · press · IBM Research Demonstrates Hybrid Spacetime PEC to Reduce Error-Mitigation Sampling Overhead by 63× | rare pair cancellation + probabilistic (baseline 0 docs/180 d); pair cosine 0.146; shared: cancellation, probabilistic |  |
| 5 | 2026-09-24 | COLLISION |  | 2026-09-23 · arXiv Quantum Physics · research · Image Compression Using Quantum Wavelet Transform and Quantum Convolutional Networks<br>2026-09-24 · Quantum Computing Report · press · Q-CTRL Executes 100-Qubit Quantum Fourier Transform Using Convolutional Compilation Strategy | rare pair convolutional + transform (baseline 0 docs/180 d); pair cosine 0.1; shared: convolutional, transform |  |
| 6 | 2026-09-29 | COLLISION |  | 2026-09-25 · IonQ Blog · vendor · IonQ | FIU Secures Florida’s First IonQ Superion Quantum System<br>2026-09-29 · Quantum Computing Report · press · Florida State University Secures $2.1M Federal Grant for Campus-Scale Quantum Communication Testbed | rare pair florida + secures (baseline 0 docs/180 d); pair cosine 0.157; shared: florida, secures |  |
| 7 | 2026-10-06 | COLLISION |  | 2026-09-25 · IonQ Blog · vendor · IonQ | FIU Secures Florida’s First IonQ Superion Quantum System<br>2026-10-06 · Quantum Computing Report · press · Florida Atlantic University Receives NIST Grant to Build South Florida Quantum Cybersecurity Workforce Ecosyst | rare pair florida + workforce (baseline 0 docs/180 d); pair cosine 0.193; shared: florida, workforce |  |
| 8 | 2026-10-13 | COLLISION |  | 2026-10-12 · arXiv Condensed Matter · research · Quantum skyrmion molecule: two quantum skyrmions bound by coherent magnon exchange<br>2026-10-13 · Quantum Computing Report · press · University of Pennsylvania Team Demonstrates On-Chip Photonic Quantum Skyrmion Transfer in Nature Physics | rare pair skyrmion + skyrmions (baseline 0 docs/180 d); pair cosine 0.17; shared: skyrmion, skyrmions |  |
| 9 | 2026-10-14 | COLLISION |  | 2026-10-13 · arXiv Quantum Physics · research · Experimental Benchmarking of a 256-Qubit Room-Temperature NV-Diamond Quantum Processor with an Optically Progr<br>2026-10-14 · Quantum Computing Report · press · SAXON Q and Fraunhofer IWU Demonstrate Record 3-Qubit Grover Search on Commercial Room-Temperature Quantum Com | rare pair grover + room-temperature (baseline 0 docs/180 d); pair cosine 0.114; shared: grover, room-temperature |  |
| 10 | 2026-10-15 | COLLISION |  | 2026-10-02 · Quantum Computing Report · press · Fermilab SQMS Center Identifies Microscopic Origins of Qubit Performance Variance Across Superconducting Trans<br>2026-10-15 · arXiv Quantum Physics · research · Superconducting circuits host two-level systems with lifetimes exceeding one second | rare pair microscopic + origins (baseline 1 docs/180 d); pair cosine 0.157; shared: microscopic, origins |  |
| 11 | 2026-10-16 | COLLISION |  | 2026-10-12 · arXiv Quantum Physics · research · Optical Detection of Coherent Nuclear Spin Control in a Molecular System at Room Temperature<br>2026-10-16 · Quantum Computing Report · press · NVision Quantum Technologies Expands into Molecular Quantum Computing with Photonic Integrated Architecture | rare pair optically + organic (baseline 1 docs/180 d); pair cosine 0.12; shared: optically, organic |  |
| 12 | 2026-10-17 | COLLISION |  | 2026-10-09 · arXiv Quantum Physics · research · QTN-RQNN: Quantum Tensor Network-Based Recurrent Quantum Neural Network<br>2026-10-17 · Quantum Computing Report · press · Kipu Quantum Demonstrates Neutral-Atom Quantum Feature Extraction for Molecular Toxicity Classification on QuE | rare pair f1-score + imbalanced (baseline 0 docs/180 d); pair cosine 0.09; shared: f1-score, imbalanced |  |
| 13 | 2026-10-17 | COLLISION |  | 2026-10-15 · arXiv Quantum Physics · research · Realization Divergence in Multi-Provider Quantum Computing: A Pre-Registered Study of What Survives Measuremen<br>2026-10-17 · Quantum Computing Report · press · Open Quantum Launches Native Qrisp Integration for High-Level QPU Execution Across IonQ, Rigetti, IQM, and AQT | rare pair iqm + rigetti (baseline 0 docs/180 d); pair cosine 0.132; shared: iqm, rigetti |  |
| 14 | 2026-10-19 | COLLISION |  | 2026-10-10 · arXiv Quantum Physics · research · Fast continuous ion transport through X-junctions with low motional excitation for QCCD architectures<br>2026-10-19 · IonQ Blog · vendor · IonQ | IonQ Achieves Record 1 kHz Quantum Interconnect Speed | rare pair ion + speed (baseline 1 docs/180 d); pair cosine 0.103; shared: ion, speed |  |
| 15 | 2026-10-27 | COLLISION |  | 2026-10-15 · Quantum Computing Report · press · Germany Issues Joint Federal PQC Migration Guidelines to Align with EU Post-Quantum Roadmap<br>2026-10-27 · NIST News · policy · NIST Report Provides Guidelines for Transition to Post-Quantum Cryptography Standards | rare pair federal + guidelines (baseline 0 docs/180 d); pair cosine 0.204; shared: federal, guidelines |  |
| 16 | 2026-10-28 | COLLISION |  | 2026-10-19 · IonQ Blog · vendor · IonQ | IonQ to Acquire Elisity for $1.3B to Advance Quantum Security<br>2026-10-28 · Quantum Computing Report · press · IonQ Deploys Intercontinental Hybrid QKD and PQC Architecture Securing Enterprise Links Between Geneva and Seo | rare pair ionq + securing (baseline 0 docs/180 d); pair cosine 0.278; shared: ionq, securing |  |
| 17 | 2026-10-29 | COLLISION |  | 2026-10-21 · arXiv Quantum Physics · research · Mamba Quantum Eigensolver (MQE): A Selective State Space Model for Scalable Ground State Simulations in Quantu<br>2026-10-29 · Quantum Computing Report · press · Yonsei University Researchers Develop Mamba State-Space Neural Decoder to Enable Real-Time Quantum Error Corre | rare pair mamba + transformer (baseline 0 docs/180 d); pair cosine 0.136; shared: mamba, transformer |  |
| 18 | 2026-11-03 | COLLISION |  | 2026-11-02 · arXiv Quantum Physics · research · eigenkit: A Provider-Neutral Quantum Computing Library<br>2026-11-03 · The Quantum Insider · press · EigenOrbit Study Compares 12 Quantum Computing Backends | rare pair eigenkit + library (baseline 1 docs/180 d); pair cosine 0.267; shared: eigenkit, library |  |
| 19 | 2026-11-16 | COLLISION |  | 2026-11-10 · Quantum Computing Report · press · Google DeepMind and Google Quantum AI Use Lean 4 to Discover Formally Verified Quantum Algorithms<br>2026-11-16 · arXiv Quantum Physics · research · Specifying & Verifying Quantum Error-Correcting Codes | rare pair formally + verified (baseline 1 docs/180 d); pair cosine 0.105; shared: formally, verified |  |
| 20 | 2026-11-18 | COLLISION |  | 2026-11-09 · arXiv Quantum Physics · research · The simulability frontiers of photonic quantum computing<br>2026-11-18 · Quantum Computing Report · press · Quandela and NVIDIA Benchmark Photonic Quantum Simulability Frontiers on H100 GPUs | rare pair frontier + simulability (baseline 0 docs/180 d); pair cosine 0.262; shared: frontier, simulability |  |
| 21 | 2026-11-19 | COLLISION |  | 2026-11-08 · Quantum Computing Report · press · Riverlane Demonstrates Data-Driven DEM Augmentation to Reduce Surface-Code Logical Errors<br>2026-11-19 · arXiv Quantum Physics · research · Non-Binary Detector Error Models | rare pair dem + dems (baseline 1 docs/180 d); pair cosine 0.191; shared: dem, dems |  |
| 22 | 2026-12-06 | COLLISION |  | 2026-12-05 · IonQ Blog · vendor · IonQ | IonQ Selected for UK ProQure Program to Build 256-Qubit System<br>2026-12-06 · Quantum Computing Report · press · Aegiq Secures £14 Million ($18.2 Million USD) UK ProQure Contract to Build Rack-Scale Photonic Quantum Testbed | rare pair build + proqure (baseline 0 docs/180 d); pair cosine 0.22; shared: build, proqure |  |
| 23 | 2026-12-08 | COLLISION |  | 2026-12-03 · Quantum Computing Report · press · C12 and Isentroniq Launch €3.7 Million ($4.01 Million USD) SPINSCALE Project to Cut Cryogenic Wiring Heat Load<br>2026-12-08 · arXiv Quantum Physics · research · Microwave Drive and Flux Bias of Superconducting Qubits with a Single Line per Qubit | rare pair heat + load (baseline 1 docs/180 d); pair cosine 0.138; shared: heat, load |  |
| 24 | 2026-12-10 | COLLISION |  | 2026-12-09 · Google Research Blog · vendor · Bringing a Google quantum computer to MIT’s campus<br>2026-12-10 · Quantum Computing Report · press · Google Quantum AI and MIT Announce First Commercial On-Premises Quantum Computer Deployment at MIT’s Quantum S | rare pair google + mit (baseline 1 docs/180 d); pair cosine 0.276; shared: google, mit |  |
| 25 | 2026-12-15 | COLLISION |  | 2026-12-09 · Quantum Computing Report · press · University of Toronto Researchers Demonstrate Three-User Twin-Field QKD Network Over 127 Kilometers Without Ac<br>2026-12-15 · arXiv Quantum Physics · research · Practical phase-noise considerations for deployed twin-field quantum key distribution | rare pair stabilization + twin-field (baseline 1 docs/180 d); pair cosine 0.21; shared: stabilization, twin-field |  |
| 26 | 2026-12-16 | COLLISION |  | 2026-12-05 · Quantum Computing Report · press · S-Transistors Reports 99.86% Pilot-Line Wafer Yield for Graphene-Based Superconducting Transistors<br>2026-12-16 · arXiv CS (cs.CR, cs.ET) · research · Pre-Q-Day Watch: A Daily Web Tracker for the Post-Quantum Transition After Early AI-Driven Cryptographic Warni | rare pair december + reports (baseline 0 docs/180 d); pair cosine 0.043; shared: december, reports |  |
| 27 | 2026-06-25 | COLLISION | echo? | 2026-06-15 · AWS Quantum Computing Blog · vendor · AWS Deepens Strategic Collaboration with QuEra to Bring Fault-Tolerant Quantum Computing to Amazon Braket<br>2026-06-25 · Quantum Computing Report · press · QuEra Updates Neutral-Atom Quantum Roadmap with 2028 Fault-Tolerant Launch on Amazon Braket | rare pair amazon + quera (baseline 0 docs/180 d); pair cosine 0.304; shared: amazon, braket, quera |  |
| 28 | 2026-09-25 | COLLISION | echo? | 2026-09-25 · Quantum Computing Report · press · Florida International University Contracts IonQ for On-Premises Superion 256 Trapped-Ion Quantum Computer<br>2026-09-25 · IonQ Blog · vendor · IonQ | IonQ Superion 256 to Power NVIDIA Quantum Research Center | rare pair 256 + ionq (baseline 0 docs/180 d); pair cosine 0.363; shared: 256, ionq, superion |  |
| 29 | 2026-09-25 | COLLISION | echo? | 2026-09-23 · Quantum Computing Report · press · IonQ Demonstrates Real-Time QEC Decoding at MegaQuOp Scale on Single Commodity CPU<br>2026-09-25 · IonQ Blog · vendor · IonQ | IonQ Breakthrough: CPU-Powered Quantum Error Correction | rare pair cpu + ionq (baseline 1 docs/180 d); pair cosine 0.359; shared: cpu, ionq |  |
| 30 | 2026-09-25 | COLLISION | echo? | 2026-09-25 · Quantum Computing Report · press · Florida International University Contracts IonQ for On-Premises Superion 256 Trapped-Ion Quantum Computer<br>2026-09-25 · IonQ Blog · vendor · IonQ | FIU Secures Florida’s First IonQ Superion Quantum System | rare pair florida + install (baseline 0 docs/180 d); pair cosine 0.679; shared: florida, install, ionq, on-premises, superion |  |
| 31 | 2026-10-10 | COLLISION | echo? | 2026-10-01 · arXiv Quantum Physics · research · Halving the cost of QROM again via dense encoding<br>2026-10-10 · Quantum Computing Report · press · Xanadu Cuts Quantum Read-Only Memory Costs by ~4x via Dense Encoding | rare pair dense + packets (baseline 0 docs/180 d); pair cosine 0.259; shared: dense, packets, qrom |  |
| 32 | 2026-10-17 | COLLISION | echo? | 2026-10-13 · arXiv Condensed Matter · research · Non-Abelian quantum Hall states at strong Landau level mixing: finding anyons with first-principles AI<br>2026-10-17 · Quantum Computing Report · press · MIT Physicists Use First-Principles AI to Resolve Non-Abelian Anyon Order at Strong Landau Level Mixing | rare pair landau + mixing (baseline 0 docs/180 d); pair cosine 0.301; shared: landau, mixing, non-abelian |  |
| 33 | 2026-10-19 | COLLISION | echo? | 2026-10-12 · Quantum Computing Report · press · IonQ to Acquire Elisity for Up to $1.3 Billion to Integrate Zero Trust with Post-Quantum Cybersecurity<br>2026-10-19 · IonQ Blog · vendor · IonQ | IonQ to Acquire Elisity for $1.3B to Advance Quantum Security | rare pair acquire + elisity (baseline 0 docs/180 d); pair cosine 0.547; shared: acquire, elisity, ionq, trust |  |
| 34 | 2026-10-19 | COLLISION | echo? | 2026-10-09 · Quantum Computing Report · press · IonQ Demonstrates 1 kHz Memory-Enhanced Quantum Interconnect Connecting Trapped Ions and Diamond Color Centers<br>2026-10-19 · IonQ Blog · vendor · IonQ | IonQ Achieves Record 1 kHz Quantum Interconnect Speed | rare pair interconnect + ionq (baseline 0 docs/180 d); pair cosine 0.471; shared: interconnect, ionq, khz, trapped |  |
| 35 | 2026-10-27 | COLLISION | echo? | 2026-10-27 · NIST News · policy · NIST Report Provides Guidelines for Transition to Post-Quantum Cryptography Standards<br>2026-10-27 · The Quantum Insider · press · NIST Report Provides Guidelines for Transition to Post-Quantum Cryptography Standards | rare pair guidelines + road (baseline 0 docs/180 d); pair cosine 0.401; shared: guidelines, road |  |
| 36 | 2026-10-31 | COLLISION | echo? | 2026-10-26 · arXiv Quantum Physics · research · Suppressing microwave crosstalk in superconducting quantum processors by designing parasitic drive capacitance<br>2026-10-31 · Quantum Computing Report · press · Chalmers University Demonstrates Hardware-Level Microwave Crosstalk Suppression via Parasitic Capacitance Engi | rare pair capacitances + crosstalk (baseline 0 docs/180 d); pair cosine 0.352; shared: capacitances, crosstalk, parasitic |  |
| 37 | 2026-10-31 | COLLISION | echo? | 2026-10-27 · arXiv Quantum Physics · research · Deployed entanglement-based BBM92 quantum key distribution using frequency-converted photons emitted by a quan<br>2026-10-31 · Quantum Computing Report · press · University of Stuttgart Deploys Quantum Dot QKD Link Using Frequency Conversion Over Campus Fiber | rare pair conversion + dot (baseline 0 docs/180 d); pair cosine 0.35; shared: conversion, dot, stuttgart |  |
| 38 | 2026-11-04 | COLLISION | echo? | 2026-11-04 · Quantum Computing Report · press · IonQ Completes $1.15B Acquisition of Elisity to Integrate Zero Trust with Quantum Security<br>2026-11-04 · IonQ Blog · vendor · IonQ | IonQ Acquires Elisity: Uniting Zero Trust & Quantum Security | rare pair completes + elisity (baseline 0 docs/180 d); pair cosine 0.538; shared: acquisition, completes, elisity, ionq, trust |  |
| 39 | 2026-11-16 | COLLISION | echo? | 2026-11-10 · arXiv Quantum Physics · research · Cross-Platform Benchmarking of GHZ-State Generation in Quantum Processors via Cloud Services<br>2026-11-16 · Quantum Computing Report · press · Cross-Platform Cloud Benchmark Reveals Wide Gap Between Physical Qubit Counts and Entangled GHZ State Sizes | rare pair cross-platform + ghz (baseline 0 docs/180 d); pair cosine 0.32; shared: cross-platform, ghz, multipartite |  |
| 40 | 2026-11-20 | COLLISION | echo? | 2026-11-16 · arXiv Quantum Physics · research · Specifying & Verifying Quantum Error-Correcting Codes<br>2026-11-20 · Quantum Computing Report · press · Researchers Introduce QECLean Framework to Formally Verify Quantum Error-Correcting Codes in Lean 4 | rare pair error-correcting + formally (baseline 0 docs/180 d); pair cosine 0.367; shared: error-correcting, formally, verifying |  |
| 41 | 2026-11-24 | COLLISION | echo? | 2026-11-24 · IonQ Blog · vendor · IonQ | IonQ & IDEMIA Validate QKD for Critical Communications<br>2026-11-24 · Quantum Computing Report · press · IDEMIA Secure Transactions and IonQ Validate QKD Interoperability with IDEMIA Sphere Cybersecurity Platform | rare pair idemia + interoperability (baseline 0 docs/180 d); pair cosine 0.647; shared: idemia, interoperability, ionq, transactions |  |
| 42 | 2026-12-03 | COLLISION | echo? | 2026-11-28 · Quantum Computing Report · press · Algorithmiq and IBM Quantum Execute 40-Qubit Discrete-Time Quantum Walks on Biological Networks<br>2026-12-03 · arXiv Quantum Physics · research · Realization of Discrete-Time Quantum Walks via Dynamic Circuits | rare pair discrete-time + dtqws (baseline 1 docs/180 d); pair cosine 0.177; shared: discrete-time, dtqws, walks |  |
| 43 | 2026-12-05 | COLLISION | echo? | 2026-12-03 · arXiv Quantum Physics · research · Improved quantum algorithm for factoring integers with Jacobi symbol<br>2026-12-05 · Quantum Computing Report · press · IBM Research Cuts Logical Qubit and Toffoli Gate Costs by Over 50% for Structured Integer Factoring | rare pair factoring + toffoli (baseline 1 docs/180 d); pair cosine 0.262; shared: factoring, integers, toffoli |  |
| 44 | 2026-12-07 | COLLISION | echo? | 2026-12-05 · IonQ Blog · vendor · IonQ | IonQ Selected for UK ProQure Program to Build 256-Qubit System<br>2026-12-07 · Quantum Computing Report · press · IonQ Wins £12.9 Million ($16.7 Million USD) UK ProQure Contract to Build 256-Qubit OCTET System at NQCC | rare pair 256-qubit + build (baseline 0 docs/180 d); pair cosine 0.68; shared: 256-qubit, build, ionq, nqcc, proqure |  |
| 45 | 2026-12-08 | COLLISION | echo? | 2026-12-07 · IonQ Blog · vendor · IonQ | IonQ & Notch Compute Partner to Build Utah’s Quantum Hub<br>2026-12-08 · Quantum Computing Report · press · IonQ and Notch Compute Sign Three-Year Agreement to Deploy 100-Qubit Tempo System, QKD Network, and Optical Cl | rare pair 100-qubit + ionq (baseline 0 docs/180 d); pair cosine 0.649; shared: 100-qubit, clock, ionq, tempo |  |
| 46 | 2026-12-10 | COLLISION | echo? | 2026-12-01 · Quantum Computing Report · press · Q-CTRL Demonstrates Record-Fidelity Magic State Cultivation with Lattice-Surgery Escape on IBM Quantum Hardwar<br>2026-12-10 · arXiv Quantum Physics · research · Parallel escape of cultivated magic states into quantum LDPC codes | rare pair cultivated + escape (baseline 0 docs/180 d); pair cosine 0.217; shared: cultivated, cultivation, escape |  |
| 47 | 2026-12-13 | COLLISION | echo? | 2026-12-10 · arXiv Quantum Physics · research · Coherent-core simulation of out-of-time-order correlators<br>2026-12-13 · Quantum Computing Report · press · Researchers Reproduce Google’s 65-Qubit Quantum Echoes Benchmark on a Standard CPU Using Coherent-Core Simulat | rare pair ccs + coherent-core (baseline 0 docs/180 d); pair cosine 0.291; shared: ccs, coherent-core, snr |  |

## Weekly fire counts

| week | fires |
|---|---|
| 2026-W26 | 1 |
| 2026-W28 | 2 |
| 2026-W35 | 1 |
| 2026-W38 | 1 |
| 2026-W39 | 4 |
| 2026-W40 | 1 |
| 2026-W41 | 2 |
| 2026-W42 | 7 |
| 2026-W43 | 3 |
| 2026-W44 | 6 |
| 2026-W45 | 2 |
| 2026-W47 | 5 |
| 2026-W48 | 1 |
| 2026-W49 | 3 |
| 2026-W50 | 6 |
| 2026-W51 | 2 |

## Sensitivity sweep (reported, never chosen from)

| trigger | params | fires | suppressed/echoes |
|---|---|---|---|
| GAP | cosine=0.25, window_days=14 | 2 | 0 |
| GAP | cosine=0.25, window_days=30 | 2 | 0 |
| GAP | cosine=0.25, window_days=60 | 2 | 0 |
| GAP | cosine=0.35, window_days=14 | 0 | 0 |
| GAP | cosine=0.35, window_days=30 | 0 | 0 |
| GAP | cosine=0.35, window_days=60 | 0 | 0 |
| GAP | cosine=0.45, window_days=14 | 0 | 0 |
| GAP | cosine=0.45, window_days=30 | 0 | 0 |
| GAP | cosine=0.45, window_days=60 | 0 | 0 |
| COLLISION | baseline_max=0, window_days=7, min_shared=2 | 21 | 1 |
| COLLISION | baseline_max=0, window_days=7, min_shared=3 | 12 | 0 |
| COLLISION | baseline_max=0, window_days=14, min_shared=2 | 34 | 1 |
| COLLISION | baseline_max=0, window_days=14, min_shared=3 | 17 | 0 |
| COLLISION | baseline_max=0, window_days=30, min_shared=2 | 47 | 2 |
| COLLISION | baseline_max=0, window_days=30, min_shared=3 | 21 | 0 |
| COLLISION | baseline_max=1, window_days=7, min_shared=2 | 31 | 3 |
| COLLISION | baseline_max=1, window_days=7, min_shared=3 | 14 | 1 |
| COLLISION | baseline_max=1, window_days=14, min_shared=2 | 47 | 3 |
| COLLISION | baseline_max=1, window_days=14, min_shared=3 | 19 | 1 |
| COLLISION | baseline_max=1, window_days=30, min_shared=2 | 65 | 13 |
| COLLISION | baseline_max=1, window_days=30, min_shared=3 | 23 | 3 |
| COLLISION | baseline_max=3, window_days=7, min_shared=2 | 32 | 3 |
| COLLISION | baseline_max=3, window_days=7, min_shared=3 | 14 | 1 |
| COLLISION | baseline_max=3, window_days=14, min_shared=2 | 51 | 3 |
| COLLISION | baseline_max=3, window_days=14, min_shared=3 | 19 | 1 |
| COLLISION | baseline_max=3, window_days=30, min_shared=2 | 73 | 14 |
| COLLISION | baseline_max=3, window_days=30, min_shared=3 | 23 | 3 |
