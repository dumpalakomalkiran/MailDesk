"""Run two synthetic drafting cases through the installed local model."""
import time
import engine

for subject, question, history in [
    ("Project scope", "Can you send the latest scope before we plan the review?", ""),
    ("Interview availability", "Can you confirm your availability and expected rate?", "Recruiter: We have a senior Angular opening.\nCandidate: I would like to learn more.")
]:
    mail={"Subject":subject,"body":question,"history":history}
    start=time.monotonic()
    try:
        answer=engine.draft(mail)
    except Exception as error:
        raise SystemExit(f"Local model unavailable or returned an incomplete result: {error}")
    print(subject, answer["state"], f"{time.monotonic()-start:.1f}s elapsed")
    print(answer.get("body",""), mail["usage"], sep="\n")

