from nutikacompile import compile_with_nuitka

wholecommand = compile_with_nuitka(
    pyfile=r"D:\\GitHub\\IPXCopilot\\IPXCopilot\\IPXCopilot.py",
    icon=r'D:\\GitHub\\IPXCopilot\\IPXCopilot\\icon.ico',
    disable_console=False,
    file_version="1.2.1.0",
    onefile=False,
    outputdir="D:\\GitHub\\IPXCopilot\\dist",
    addfiles=[
        r"templates/index.html",
        r"static/icon.ico",
        r"static/pattern_large.png",
    ],
    delete_onefile_temp=False,  # creates a permanent cache folder
    needs_admin=True,
    arguments2add="--include-module=transformers --include-module=PIL.Image "
    "--include-module=langchain_core "
    "--include-module=langchain_huggingface "
    "--include-module=langchain_community "
    "--include-module=langchain_community.embeddings.huggingface "
    "--include-module=langchain_community.vectorstores.faiss "
    "--include-module=transformers.image_utils --include-module=PIL "
    "--include-distribution-metadata=torchaudio "
    "--include-distribution-metadata=coloredlogs "
    "--include-distribution-metadata=tiktoken "
    "--mingw64 --noinclude-numba-mode=nofollow",
)
print('\n', wholecommand)