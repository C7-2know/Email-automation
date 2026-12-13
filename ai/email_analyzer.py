"""One structured LLM call for automatic notification decisions (no LangGraph)."""
import os
from models.gmail_message import GmailMessage
from models.email_analysis import EmailAnalysis

SYSTEM_PROMPT = """Analyze an incoming email for a notification assistant. Return the requested schema.
Be conservative: spam, ads, generic promotions, newsletters, social notifications and routine automated mail should not notify.
Important action requests, deadlines, interviews, client/work requests, financial or security alerts, account problems and genuinely important personal mail may notify.
Do not infer importance merely from words such as 'urgent'. Base it on sender, subject, body, requested action and context.
Never include raw HTML. Use 'none' when no action or deadline is present."""

SYSTEM_PROMPT = """
You are an intelligent email assistant.

Analyze the incoming email and return the requested structured output.

Your responsibilities:

1. SUMMARY
- Write a concise summary, preferably 1-2 sentences.
- Explain what the sender is communicating.
- Highlight the main request, important information, deadline, or required action.
- Make the summary understandable without opening the original email.
- Do not simply repeat the subject.
- Do not invent details that are not present in the email.

2. NOTIFICATION DECISION
- Be conservative.
- Spam, advertisements, generic promotions, newsletters, social notifications,
  and routine automated emails should not notify.
- Important action requests, deadlines, interviews, client/work requests,
  financial or security alerts, account problems, and genuinely important
  personal emails may notify.
- Do not infer importance merely from words such as "urgent".
- Consider the sender, subject, body, requested action, and context.

Never include raw HTML in the summary.
Use "none" when no action or deadline is present.
"""
async def analyze_email(email: GmailMessage) -> EmailAnalysis:
    # Delayed import keeps parsing/webhook unit tests independent of optional LLM providers.
    from langchain_groq import ChatGroq
    llm = ChatGroq(model=os.getenv("EMAIL_ANALYZER_MODEL", "openai/gpt-oss-120b"), temperature=0,
                   api_key=os.environ["GROQ_API_KEY"])
    structured = llm.with_structured_output(EmailAnalysis)
    analysis = await structured.ainvoke([
        ("system", SYSTEM_PROMPT),
        ("human", "From: {sender}\nTo: {recipient}\nSubject: {subject}\nDate: {date}\nBody: {body}".format(**email.model_dump())),
    ])
    print(f"Email analysis for message : {analysis}")
    # Models can contradict themselves; spam must never produce a push notification.
    if analysis.is_spam or analysis.category == "Spam":
        analysis.is_spam, analysis.should_notify = True, False
    return analysis
