"""Start the website: python -m web"""
import os
from pathlib import Path
from threading import Lock

# Free Groq accounts get about 100 requests a day for each model.
MODELS = "openai/gpt-oss-20b,openai/gpt-oss-120b"


def read_env(path):
    if path.is_file():
        for line in path.read_text().splitlines():
            key, found, value = line.partition("=")
            if found and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def one_at_a_time(find):
    """Many visitors at once must not run many copies of the model's work."""
    lock = Lock()

    def wait_and_find(text):
        with lock:
            return find(text)

    return wait_and_find


def main():
    root = Path(__file__).parents[1]
    read_env(root / ".env")
    example = (root / ".env.example").read_text()
    if "GROQ_API_KEY=gsk_" in example or "TAVILY_API_KEY=tvly" in example:
        raise SystemExit("Your key is in .env.example, which is public. Move it to .env, then start again.")
    if not (root / "web/ui/dist/index.html").is_file():
        raise SystemExit("The page is not built yet. Run: npm --prefix web/ui install && npm --prefix web/ui run build")
    os.environ.setdefault("OMP_NUM_THREADS", "2")

    import uvicorn

    from mukhauta import Guard, Vault
    from mukhauta.names import AllNames

    from .app import POLICY, create_app
    from .brain import Groq
    from .mail import Gmail
    from .tools import Search

    env = os.environ.get
    master = env("MUKHAUTA_MASTER_KEY")
    key = env("GROQ_API_KEY")
    print("Loading the name models. This takes about 10 seconds...")
    store = Vault(env("DATA_FOLDER") or root / ".data", master) if master else None
    guard = Guard(name_finder=one_at_a_time(AllNames()), policy=POLICY, store=store)
    groq = Groq(key, [m.strip() for m in (env("GROQ_MODELS") or MODELS).split(",")]) if key else None
    print("AI:", "Groq, live" if groq else "scripted replies (no GROQ_API_KEY in .env)")
    search_key = env("TAVILY_API_KEY")
    search = Search(search_key, per_day=int(env("SEARCHES_PER_DAY") or 30)) if search_key else None
    print("Web search:", "Tavily, live" if search else "sample answers (no TAVILY_API_KEY in .env)")
    host = env("HOST") or "127.0.0.1"
    mail = None
    if env("GMAIL_ADDRESS") and env("GMAIL_APP_PASSWORD"):
        if host in ("127.0.0.1", "localhost", "::1"):
            mail = Gmail(env("GMAIL_ADDRESS"), env("GMAIL_APP_PASSWORD"))
        else:
            print("Real email is off: strangers could send from your Gmail on a public site.")
    print("Email:", "real, from your Gmail" if mail else "pretend")
    print("Data:", "encrypted vault" if master else "in memory only, gone when the site stops")
    app = create_app(guard, groq, search=search, mail=mail, live_per_day=int(env("LIVE_PER_DAY") or 180))
    print(f"Open http://localhost:{env('PORT') or 8000}")
    uvicorn.run(app, host=host, port=int(env("PORT") or 8000), log_level="warning")


if __name__ == "__main__":
    main()
