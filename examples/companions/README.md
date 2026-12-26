# Drive Library Companion Problem Books

Generated directly from Hugging Face datasets using `src/pbg_minimal/cli.py` + `src/pbg_minimal/pdf_fallback.py` (native PDF sidebar bookmarks, clickable `Topic × Difficulty` Matrix, Compact Final Answer Key, section-aware running headers, wrapped code/test blocks, and Concept Index).

| PDF | Source Dataset | Rows Fetched | Pages | Size | Matching Drive Folder |
|---|---|---:|---:|---:|---|
| [financebench_problem_book.pdf](financebench_problem_book.pdf) | `PatronusAI/financebench` | **150 / 150 (full)** | 40 | 188 KB | `Business_And_Finance/Examinations_0/` |
| [humanevalplus_algorithms_book.pdf](humanevalplus_algorithms_book.pdf) | `evalplus/humanevalplus` | **164 / 164 (full)** | 204 | 502 KB | `Computer_Algorithms_2/` |
| [scibench_college_stem_book.pdf](scibench_college_stem_book.pdf) | `xw27/scibench` | 100 / 692 (sample) | 36 | 166 KB | `Physics_Quantum_Mechanics_1/`, `Physics_Thermodynamics_3/`, `Mathematics_Applied_2/` |
| [olympiadbench_physics_book.pdf](olympiadbench_physics_book.pdf) | `Hothan/OlympiadBench` (`OE_MM_physics_en_COMP`) | 100 (sample) | 257 | 548 KB | `Physics_General_1/`, `Physics_Thermodynamics_3/` |
| [olympiadbench_math_text_book.pdf](olympiadbench_math_text_book.pdf) | `Hothan/OlympiadBench` (`OE_TO_maths_en_COMP`) | 100 (sample) | 212 | 566 KB | `Mathematics_General_14/`, `Mathematics_Proof_Writing_7/` |

*Note: These PDFs use the ReportLab raw-LaTeX fallback renderer because `tectonic`/`pdflatex` were not installed on the build VM. Source LaTeX notation is preserved verbatim.*

Existing flagship books in `examples/` also pair directly with the Drive library:
* [theoremqa_landscape_problem_book.pdf](../theoremqa_landscape_problem_book.pdf) → `Mathematics_General_14/`, `Physics_General_1/`, `Business_And_Finance/`
* [mbpp_python_problem_book.pdf](../mbpp_python_problem_book.pdf) → `Computer_Algorithms_2/`
* [kernelbench_cuda_challenge_book.pdf](../kernelbench_cuda_challenge_book.pdf) → `Computer_NVIDIA_AND_CUDA_1/`
