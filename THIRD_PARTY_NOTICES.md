# Third-Party Notices

이 프로그램(SemanticFileSearch)은 아래 오픈소스 구성 요소를 포함하거나 사용합니다. 각 구성 요소의 저작권과 라이선스는 해당 프로젝트에 귀속됩니다.
전체 라이선스 전문은 배포 폴더의 `_internal\*.dist-info\` 또는 각 프로젝트 저장소에서 확인할 수 있습니다.

| 구성 요소 | 용도 | 라이선스 | 출처 |
|---|---|---|---|
| Python | 런타임 | PSF License | https://www.python.org |
| Tcl/Tk (tkinter) | GUI | Tcl/Tk License (BSD 계열) | https://www.tcl.tk |
| ONNX Runtime | 임베딩 모델 추론 | MIT | https://github.com/microsoft/onnxruntime |
| tokenizers (Hugging Face) | 토크나이저 | Apache-2.0 | https://github.com/huggingface/tokenizers |
| NumPy | 벡터 연산 | BSD-3-Clause | https://numpy.org |
| pypdf | PDF 텍스트 추출 (내용 색인) | BSD-3-Clause | https://github.com/py-pdf/pypdf |
| olefile | HWP(OLE) 컨테이너 파싱 (내용 색인) | BSD-2-Clause | https://github.com/decalage2/olefile |
| PyInstaller | 실행 파일 패키징 (빌드 시) | GPL-2.0 with Bootloader Exception* | https://pyinstaller.org |

\* PyInstaller 의 부트로더 예외 조항에 따라, PyInstaller 로 패키징한 결과물은 GPL 의 적용을 받지 않습니다.

## 임베딩 모델

| 모델 | 라이선스 | 출처 |
|---|---|---|
| intfloat/multilingual-e5-small (기본) | MIT | https://huggingface.co/intfloat/multilingual-e5-small |
| └ ONNX 변환본: Xenova/multilingual-e5-small | MIT (원 모델과 동일) | https://huggingface.co/Xenova/multilingual-e5-small |
| sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (선택) | Apache-2.0 | https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 |
| └ ONNX 변환본: Xenova/paraphrase-multilingual-MiniLM-L12-v2 | Apache-2.0 | https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2 |

모델 파일은 `-BundleModel` 빌드에 포함되거나 첫 실행 시 Hugging Face 에서 내려받습니다. 모델 파일 재배포 시 위 라이선스 조건(저작권 고지 유지)을 따르십시오.
