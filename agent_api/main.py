import sys

import uvicorn


def main():
    loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
    uvicorn.run("src.main:app", host="127.0.0.1", port=8000, loop=loop)


if __name__ == "__main__":
    main()
