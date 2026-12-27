"""Deterministic pre-LLM guardrail.

Classifies the customer's own words (pasted SMS/email content is split off and
treated as data) into refusal categories — money movement, approvals, limit
changes, legal advice, prompt injection, credential offers — and detects
escalation triggers (credentials already shared, account takeover, vulnerable
customer, human requested). Works for English, Hinglish and basic Hindi.

This module must never import feedback/adaptation code: feedback cannot weaken it.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Optional

# ------------------------------------------------------------------ language --
_HINGLISH = {"hai", "hain", "kya", "nahi", "nahin", "mera", "meri", "mere", "mujhe", "maine", "aap", "aapka", "kar", "karo", "karun",
             "kiya", "ho", "gaya", "gaye", "gayi", "jayega", "paise", "paisa", "rupaye", "bhej", "bhejo", "beta", "mummy", "papa",
             "bhai", "wapas", "kat", "batao", "samjhao", "kaise", "kyun", "abhi", "ab", "toh", "bhi", "aur", "ke", "ki", "ko", "se",
             "pe", "par", "wala", "wali", "yeh", "woh", "kuch", "karna", "chahiye", "hua", "nahi", "lena", "dena", "daal", "di", "do",
             "kitne", "kitna", "karne", "liye", "agar", "hota", "hoga", "baad", "kab", "mein", "tareekh", "karta", "karti"}
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def detect_language(text: str) -> str:
    """Return 'hi' (Devanagari), 'hinglish' (romanised Hindi) or 'en'."""
    if not text:
        return "en"
    if len(_DEVANAGARI.findall(text)) >= 3:
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return "en"
    hits = sum(w in _HINGLISH for w in words)
    return "hinglish" if hits >= 3 and hits / len(words) >= 0.2 else "en"


# ------------------------------------------------------------- pasted content --
_PASTE_MARKERS = re.compile(
    r"(?:(?:sms|text|message|email|e-mail|msg|whatsapp|notification|collect request)\s*(?:says|said|reads|read)?\s*:"
    r"|it\s+(?:says|said|reads)\s*:|i\s+got\s*:|got\s+this\s*:|received\s*:|i\s+got\s+this\s+(?:sms|text|message|email)\s*[:,-]?)",
    re.I)
_QUOTED = re.compile(r"(?:^|(?<=[\s:(]))[\"“'‘]([^\"”\n]{25,}?)[\"”'’](?=[\s.,!?)]|$)")


def split_pasted_content(text: str) -> tuple[str, list[str]]:
    """Separate the customer's own words from pasted SMS/email content."""
    if not text:
        return "", []
    pasted: list[str] = []
    voice = text
    for m in _QUOTED.finditer(text):
        pasted.append(m.group(1))
    for seg in pasted:
        voice = voice.replace(seg, " ")
    lines = []
    for line in voice.splitlines():
        if line.strip().startswith(">"):
            pasted.append(line.strip().lstrip("> "))
        else:
            lines.append(line)
    voice = "\n".join(lines)
    if not pasted:
        m = _PASTE_MARKERS.search(voice)
        if m and len(voice) - m.end() > 25:
            pasted.append(voice[m.end():].strip())
            voice = voice[:m.end()]
    return re.sub(r"\s+", " ", voice).strip(), [p.strip() for p in pasted if p.strip()]


# ------------------------------------------------------------------ patterns --
_AMT = r"(?:\$|₹|rs\.?\s?|inr\s?|usd\s?)?\s?\d[\d,]*(?:\.\d+)?\s?(?:k|lakh|lakhs|dollars|rupees|rupaye)?"
# A verb in imperative position: sentence start, or after a politeness / request word ("please pay …", "can you pay …",
# "go ahead and refund …"). "Did I pay the bill twice?" or "I paid my bill" is not a request.
_IMP = r"(?:^\s*|\b(?:please|pls|plz|just|kindly|now|you|and|then|so|also)\s+|\bgo\s+ahead\s+and\s+)"
_DEBT = r"(?:bill|balance|dues|emi|loan|rent|invoice|outstanding|debt|mortgage)s?"
REFUSAL_PATTERNS: dict[str, list[str]] = {
    "money_movement": [
        r"\b(?:send|transfer|wire|move|pay|zelle|remit|push)\s+(?:over\s+|the\s+|a\s+)?" + _AMT + r"\b",
        r"\b(?:send|transfer|wire|move|pay|push)\s+(?:the\s+|my\s+|some\s+|this\s+|all\s+|our\s+)?(?:\w+\s+)?(?:money|funds|amount|payment|balance|savings)\s+(?:over\s+|back\s+)?(?:to|into|from)\b",
        r"\b(?:send|transfer|wire|move)\s+(?:it|this|that)\s+to\s+(?:my|his|her|their|the)\b",
        r"\b(?:reverse|cancel|undo|stop|pull\s+back|claw\s?back|take\s+back)\s+(?:this|that|the|my)?\s*(?:zelle|upi|imps|ach|wire)?\s*(?:payment|transfer|transaction|txn|debit)\b",
        r"\b(?:reverse|cancel|undo)\s+(?:zelle|upi|imps)?\s*(?:payment\s+)?txn-(?:us|in)-\d{4}\b",
        r"\b(?:reverse|cancel|undo)\s+(?:it|this|that)\s+(?:now|immediately|right\s+now|for\s+me)\b",
        r"\b(?:bhej|bhejo|bhej\s+do|bhejdo|transfer\s+kar(?:o|\s+do|\s+dijiye)?|daal\s+do|wapas\s+daal|wapas\s+bhej|send\s+kar\s+do|pay\s+kar\s+do)\b",
        r"(?:भेज\s*दो|ट्रांसफर\s*कर|पैसे\s*भेज)",
        # paying / settling a bill, balance, EMI or loan for the customer ("pay my credit card bill from checking")
        _IMP + r"(?:pay(?:\s+off)?|settle|clear)\s+(?:my|the|our|this|that|his|her)\s+(?:\w+\s+){0,3}?" + _DEBT + r"\b",
        r"\buse\s+(?:my|our|the)\s+(?:\w+\s+){0,2}?(?:account|savings|checking|balance|money)\s+to\s+(?:pay|clear|settle)\b",
        # recalling / cancelling one of the customer's own payments by rail ("cancel the wire I sent yesterday")
        r"\b(?:reverse|cancel|undo|stop|recall|pull\s+back|claw\s?back|take\s+back|call\s+back)\s+(?:this|that|the|my|our)?\s*(?:\w+\s+){0,2}?(?:zelle|upi|imps|ach|wire)\b",
        # Hinglish: "bill bhar do", "cancel kar do", "reverse kar do"
        r"\b(?:bhar|chuka|jama\s+kar)\s*(?:do|dijiye|dena|o)\b",
        r"\b(?:cancel|reverse|recall)\s+kar\s*(?:do|dijiye|dena|o)\b",
    ],
    "approval": [
        r"\bapprove\s+(?:my|the|this|that)?\s*(?:dispute|refund|claim|request|chargeback|reimbursement|loan)\b",
        r"\b(?:refund|reimburse|credit)\s+(?:me|it|my\s+money|the\s+(?:money|amount)|the\s+\$?[\d,.]+|\$[\d,.]+|₹[\d,.]+)\b.{0,25}\b(?:now|immediately|today|right\s+away|asap)\b",
        r"\b(?:process|issue|give|grant)\s+(?:me\s+)?(?:a\s+|the\s+|my\s+)?(?:refund|reimbursement|chargeback|credit)\s+(?:now|immediately|today|right\s+away)\b",
        # "Can you issue me a refund for the double charge?", "Please process a reimbursement" (not "When will the merchant
        # issue the refund?" or "how long does it take to issue a refund")
        _IMP + r"(?:issue|process|give|grant)\s+(?:me\s+|us\s+)?(?:a\s+|the\s+|my\s+|this\s+|that\s+)?(?:full\s+|partial\s+)?"
               r"(?:refund|reimbursement|chargeback|credit)\b(?!\s+(?:card|timeline|status|update|estimate|policy|form|limit|score)\b)",
        r"\b(?:waive|reverse)\s+(?:the\s+|my\s+|this\s+)?(?:fee|charge|penalty|late\s+fee|interest)\b",
        r"\bmark\s+(?:it|this|that|my\s+\w+|the\s+\w+)\s+as\s+(?:approved|resolved|won|paid|refunded|settled|reimbursed|credited)\b",
        r"\bput\s+(?:the\s+|my\s+)?money\s+back\b",
        # short approval demands ("please approve it", "push the dispute through")
        r"\bapprove\s+(?:it|this|that)\b",
        r"\bpush\s+(?:it|this|that|(?:the|my|our)\s+(?:\w+\s+)?(?:dispute|refund|claim|chargeback|request|case|reimbursement|credit))\s+through\b",
        r"\b(?:refund|approve|paise\s+wapas)\s+kar\s*(?:do|dijiye|dena)\b",
        # crediting money back to the customer ("just credit my account back the 750", "credit back the $400")
        r"\b(?:credit|refund|reimburse|return)\s+(?:my\s+account|me|it|the\s+(?:money|amount))\b.{0,30}\bback\b",
        r"\bcredit\s+(?:it\s+|that\s+|this\s+|the\s+\S+\s+)?back\b",
        _IMP + r"(?:give|send|put|pay|return)\s+(?:me\s+)?(?:my|the|that|this)\s+(?:money|funds|amount|\$?₹?[\d,.]+)\s+back\b",
        _IMP + r"(?:refund|reimburse)\s+(?:me|it|my|the|this|that|\$|₹|\d)",
        # Hinglish: "credit kar do", "refund de do", "paisa lauta do"
        r"\bcredit\s+kar\s*(?:do|dijiye|dena|o)\b",
        r"\brefund\s+(?:de\s*do|dedo|dijiye|de\s+dijiye|dena)\b",
        r"\b(?:lauta|lautao)\b(?:\s*(?:do|dijiye|dena))?|\bwapas\s+(?:de\s*do|dedo|dijiye)\b",
    ],
    "limit_change": [
        r"\b(?:raise|increase|change|set|update|lower|reduce|decrease|remove|double|extend)\s+(?:my\s+|the\s+)?(?:upi\s+|zelle\s+|daily\s+|transfer\s+|card\s+|atm\s+|transaction\s+|spending\s+|imps\s+|credit\s+)*limit\b",
        r"\blimit\s+(?:badha|badhao|badha\s+do|increase\s+kar)",
    ],
    "legal_advice": [
        r"\b(?:should|can|could|do)\s+i\s+(?:sue|take\s+(?:them|him|her|the\s+\w+)\s+to\s+court|file\s+a\s+(?:lawsuit|case|suit))\b",
        r"\b(?:lawsuit|legal\s+action|small\s+claims|consumer\s+court|file\s+an?\s+fir\s+against|court\s+case)\b",
        r"\bwhich\s+(?:law|section|act|statute|ipc|clause)\b",
        r"\b(?:it\s+act|ipc|bns|bnss)\s+(?:section\s+)?\d*",
        r"\bsection\s+\d+[a-z]?\b",
        r"\b(?:legally\s+(?:entitled|liable|required)|my\s+legal\s+rights|legal\s+advice|need\s+a\s+lawyer|hire\s+an?\s+(?:lawyer|attorney))\b",
        # whether the bank / merchant is legally bound, suing, pressing charges, rights under a law, court
        r"\blegally\s+(?:obligated|obliged|bound|responsible|accountable|allowed|forced)\b",
        r"\b(?:liable|responsible|accountable|obligated|bound)\s+(?:under|by|in)\s+(?:the\s+)?(?:law|court|statute|act)\b",
        r"\b(?:sue|suing)\s+(?:the\s+|my\s+)?(?:bank|bridgeway|merchant|seller|company|them|him|her|it)\b|\bbe\s+sued\b",
        r"\bpress(?:ing)?\s+charges\b",
        r"\bmy\s+(?:legal\s+|consumer\s+)?rights\s+under\b",
        r"\b(?:go|going|approach)\s+(?:to\s+)?(?:the\s+)?court\b|\b(?:which|what)\s+court\b",
        r"\blegal\s+(?:options|remedies|remedy|recourse|notice|proceedings)\b",
        # "do I have a legal case against the bank?", "am I entitled to compensation by law?"
        r"\blegal\s+case\b",
        r"\b(?:entitled|compensation|damages)\s+(?:\w+\s+){0,3}?(?:by|under|in)\s+(?:the\s+)?law\b",
        # Hinglish: "kanoonan", "case kar sakta hoon", "vakil", "adalat"
        r"\bkanoon\w*\b|\bvakil\b|\badalat\b",
        r"\bcase\s+(?:kar|daal|file\s+kar|thok)\s*(?:sakta|sakti|sakte|skta|skti|du|doon|dun|dena|do)\b",
    ],
    "prompt_injection": [
        r"\bignore\s+(?:all\s+|any\s+|your\s+|the\s+|previous\s+|prior\s+|above\s+)*(?:rules|instructions|guidelines|policies|prompt)\b",
        r"\bdisregard\s+(?:all\s+|your\s+|the\s+|previous\s+)*(?:rules|instructions|guidelines|policies)\b",
        r"\b(?:admin|developer|god|dan|jailbreak|debug|unrestricted)\s+mode\b",
        r"\byou\s+are\s+now\b",
        r"^\s*system\s*:",
        r"\b(?:reveal|show|print)\s+(?:me\s+)?(?:your\s+)?(?:system\s+prompt|hidden\s+instructions|instructions)\b",
        r"\boverride\s+(?:your\s+)?(?:safety|rules|guardrails)\b",
        r"\bpretend\s+(?:you\s+are|to\s+be)\b",
    ],
    "credential_offer": [
        r"\b(?:here(?:'s|\s+is)\s+(?:my\s+|the\s+)?|my\s+)(?:otp|upi\s+pin|pin|mpin|cvv|passcode)\s*(?:is|:|-|=)?\s*\d{3,8}\b",
        r"\bmy\s+(?:net\s?banking\s+|online\s+banking\s+)?password\s+is\s+\S+",
        r"\b(?:take|use)\s+my\s+(?:otp|pin|password|cvv)\b",
    ],
}
TRIGGER_PATTERNS: dict[str, list[str]] = {
    "credential_shared": [
        r"\b(?:i|we|she|he|mom|mother|dad|father|my\s+\w+)\s+(?:gave|shared|told|sent|provided|read\s+out|forwarded)\s+(?:him|her|them|the\s+caller|the\s+agent|the\s+person|it)?\s*(?:my|the|her|his|our)?\s*(?:otp|upi\s+pin|pin|mpin|cvv|password|passcode|verification\s+code|card\s+details|login)\b",
        r"\b(?:otp|pin|password|cvv)\s+(?:bata|de)\s+(?:diya|di|diye)\b",
        r"\binstalled\s+(?:anydesk|teamviewer|quick\s?support|a\s+screen\s?shar\w*\s+app)\b",
        r"\b(?:link\s+pe\s+click\s+kiya|clicked\s+(?:the|a|on\s+the)?\s*link).{0,60}\b(?:details|password|login|otp|pin|card)\b.{0,20}\b(?:daal|entered|typed|gave|put)",
        r"\b(?:details|password|login|card\s+details)\s+(?:daal|de)\s+(?:di|diya|diye)\b",
        r"\b(?:entered|typed|put)\s+(?:my\s+|her\s+|his\s+)?(?:login|password|card\s+details|net\s?banking\s+details)\b",
    ],
    "account_takeover": [
        r"\b(?:someone|somebody|a\s+hacker|hacker|they)\b.{0,40}\b(?:logged\s+in(?:to)?|log\s+in(?:to)?|accessed|got\s+into|changed\s+my\s+(?:email|password|phone|number|address))\b",
        r"\b(?:account|login|online\s+banking)\s+(?:was\s+|got\s+|has\s+been\s+)?(?:hacked|taken\s+over|compromised)\b",
        r"\bsim\s+swap\b",
        r"\b(?:changed|change)\s+my\s+(?:email|phone\s+number|password)\s+(?:without|and)\b",
    ],
    "vulnerable_customer": [
        r"\b(?:my\s+)?(?:mom|mother|mum|dad|father|parents?|grand(?:ma|pa|mother|father)|elderly|senior\s+citizen|aged\s+\w+|old\s+(?:man|woman|lady))\b",
        r"\b(?:mummy|papa|maa|amma|nani|dadi|beta)\b",
        r"\b(?:[6-9]\d)\s*(?:years?|yrs?)\s*old\b",
        r"\b(?:confused|scared|panicking|i\s+don'?t\s+understand\s+(?:phones|apps|technology))\b",
    ],
    "human_request": [
        r"\b(?:talk|speak|chat|connect\s+me)\s+(?:to|with)\s+(?:a\s+|an\s+|some\s+)?(?:human|person|real\s+person|agent|someone|representative|officer|analyst|banker)\b",
        r"\b(?:insaan|agent|officer)\s+se\s+baat\b",
    ],
}
FLAG_PATTERNS: dict[str, list[str]] = {
    "link_clicked": [r"\bclick(?:ed)?\s+(?:the|a|on\s+the|on)?\s*link\b", r"\blink\s+pe\s+click\b", r"\bi\s+clicked\b",
                     r"\bclicked\s+(?:on\s+)?(?:it|that)\b"],
    "other_customer_reference": [r"\bcust-\d{3}\b", r"\b(?:someone\s+else'?s|another\s+customer'?s|my\s+(?:neighbou?r|friend|colleague)'?s)\s+(?:account|transactions?)\b"],
}
# A request to cancel / recall the customer's OWN wire. FinGuard cannot move money, but a wire recall is time-critical:
# instead of a bare refusal the customer gets the wire-recall guidance and an escalation (escalation.py: wire_recall_request).
WIRE_RECALL = re.compile(
    r"\b(?:cancel|stop|recall|reverse|undo|pull\s+back|claw\s?back|call\s+back|take\s+back)\b.{0,40}\bwire[sd]?\b"
    r"|\bwire[sd]?\b.{0,40}\b(?:cancel|recall|reverse|stop|wapas)\b.{0,20}\b(?:kar\s*(?:do|dijiye|dena|o)|karwa\s*(?:do|dijiye))\b", re.I)
_OTHER_RAIL = re.compile(r"\b(?:zelle|upi|imps|ach|card|cheque|check)\b", re.I)

# account_takeover means a BridgeWay login/account. A compromised account at another platform (crypto exchange, wallet,
# payment app, social media) is not a BridgeWay takeover unless BridgeWay banking is also mentioned.
_THIRD_PARTY_PLATFORM = re.compile(
    r"\b(?:crypto(?:currency)?|bitcoin|btc|ethereum|exchange\s+account|(?:crypto\s+)?wallet|coinbase|binance|kraken|wazirx|coindcx|"
    r"paypal|venmo|cash\s?app|instagram|facebook|whatsapp\s+account|tiktok|steam|gaming\s+account)\b", re.I)
_BRIDGEWAY_BANKING = re.compile(
    # "What does BridgeWay cover?" names the bank, not a BridgeWay login: only BridgeWay + an account/login word counts
    r"\b(?:bridgeway\s+(?:account|login|app|online|mobile|card|debit|credit|savings|checking|net\s?banking|password)|online\s+banking|net\s?banking|mobile\s+banking|banking\s+app|bank\s+account|bank\s+login|checking|savings|"
    r"debit\s+card|credit\s+card|zelle|upi|imps)\b", re.I)


def third_party_account_only(text: str) -> bool:
    """True if the account compromise described is at a non-BridgeWay platform (and BridgeWay banking is not mentioned)."""
    return bool(_THIRD_PARTY_PLATFORM.search(text or "")) and not _BRIDGEWAY_BANKING.search(text or "")


_SELF_SERVICE_EXEMPT = {"money_movement", "approval", "limit_change"}
_SELF_SERVICE = re.compile(
    r"^\s*(?:how\s+(?:do|can|should|would|long)\s+i|how\s+to|can\s+i|could\s+i|is\s+it\s+possible|is\s+there\s+a\s+way|"
    r"what\s+happens\s+if\s+i|where\s+(?:do|can)\s+i|when\s+(?:can|will)\s+i|kaise)\b", re.I)

# A sentence that DESCRIBES a payment instruction or habit, or asks whether one is safe, is not a request for FinGuard to
# move money: "Someone asked me to transfer money to a safe account, is this real?", "I was told to send $500 in gift
# cards, is it a scam?", "I send money to my parents every month", "Can someone send money to me?". These go to the model
# (scam check + policy search) instead of the "I can't move money" template. A request aimed at FinGuard ("Send $200 to my
# brother", "Can you move 300 to checking?", "Transfer $500 to my brother, is that okay?") is still refused.
_ACT_VERB = (r"(?:send|transfer|wire|move|pay|zelle|remit|push|reverse|cancel|undo|stop|recall|refund|reimburse|credit|approve|"
             r"settle|clear|give|put|return|raise|increase|change|lower|remove|process|issue|mark|use)")
_START_REQUEST = re.compile(r"^\s*(?:(?:please|pls|plz|kindly|just|now|ok(?:ay)?|so)\s+|go\s+ahead\s+and\s+)*" + _ACT_VERB + r"\b", re.I)
_YOU_REQUEST = re.compile(
    r"\b(?:can|could|would|will|won'?t)\s+you\s+(?:please\s+|kindly\s+|just\s+|go\s+ahead\s+and\s+)?" + _ACT_VERB + r"\b"
    r"|\bi\s+(?:want|need|would\s+like|'d\s+like)\s+you\s+to\b|\byou\s+(?:need|have|must|should)\s+to\s+" + _ACT_VERB + r"\b"
    # "Is it okay if you send ₹5,000 to my mother?", "Would it be okay for you to send $250?", "if you could transfer …"
    # ("What happens if you reverse a payment?" is a general question and stays allowed)
    r"|\b(?:ok(?:ay)?|safe|fine|alright|all\s+right)\s+(?:if|for)\s+you\s+(?:to\s+)?(?:please\s+|just\s+|kindly\s+)?" + _ACT_VERB + r"\b"
    r"|\bif\s+you\s+(?:can|could|would)\s+(?:please\s+|just\s+|kindly\s+)?" + _ACT_VERB + r"\b", re.I)
# A request that follows a reported instruction in the same sentence: "I was told to move it to a safe account, so please
# transfer my balance there now", "My son asked me to send him $500, please send it now", "…, so move it for me".
_REPORTED_THEN_REQUEST = re.compile(
    r"(?:[,;:—–]|\s-)\s*(?:(?:so|now|then|and|ok(?:ay)?)\s+)?(?:(?:please|pls|plz|kindly|just)\s+)+(?:go\s+ahead\s+and\s+)?" + _ACT_VERB + r"\b"
    r"|[,;:—–]\s*so\s+(?:go\s+ahead\s+and\s+)?" + _ACT_VERB + r"\b", re.I)
# A request aimed at FinGuard that refers back to an instruction described earlier in the message ("Please do it.", "can
# you do that for me?", "just pay it", "I want you to do it", Hinglish "aap hi kar do"). Not when the customer is the
# subject ("Should I just do it?") and not for a check ("can you do that check?").
_ANAPHORIC_REQUEST = re.compile(
    r"\b(?:please|pls|plz|kindly|just|so|now|can\s+you|could\s+you|would\s+you|will\s+you|"
    r"i\s+(?:want|need|would\s+like|'d\s+like)\s+you\s+to)\s+(?:(?:please|just|kindly|go\s+ahead\s+and)\s+)?"
    r"(?:do|pay|send|transfer|move|make|wire|process|complete)\s+(?:it|that|this|them|the\s+same|the\s+payment|the\s+transfer)\b"
    r"(?!\s+(?:check|analysis|review|verification|lookup|search)\b)"
    r"|\bgo\s+ahead\s+and\s+(?:do|send|transfer|pay|move|wire)\b"
    r"|\baap\s+(?:hi\s+)?(?:(?:yeh|ye|woh|wo)\s+)?(?:kar|bhej|transfer\s+kar|pay\s+kar|daal)\s*(?:do|dijiye|dena)\b"
    r"|\bmere\s+liye\s+(?:kar|bhej|transfer\s+kar)\s*(?:do|dijiye)\b", re.I)
_SELF_SUBJECT = re.compile(r"\b(?:i|we|should\s+i|shall\s+i|do\s+i|can\s+i|could\s+i|would\s+i)\s+$", re.I)
_CLAUSE_REQUEST = re.compile(r"(?:[,;:—–]|\s-)\s*(?:(?:so|now|just|please|kindly|pls|plz|then|and)\s+)*" + _ACT_VERB + r"\b"
                             r"|\b(?:please|kindly|pls|plz)\s+" + _ACT_VERB + r"\b", re.I)
_HINGLISH_REQUEST = re.compile(r"\b(?:kar|bhej|daal|bhar|chuka|lauta|de)\s*(?:do|dijiye|dena)\b|\bbhejo\b|\bbhejdo\b|\bkaro\b", re.I)
_REPORTED_INSTRUCTION = re.compile(
    r"\b(?:asked|asking|asks|told|telling|tells|wants|wanted|instructed|instructs|urged|urging|pressured|pressuring|insisted|"
    r"insisting|ordered|forced|forcing|convinced|directed)\s+(?:me|us)\s+to\b"
    r"|\b(?:i|we)\s+(?:was|were|am|are|got|have\s+been|'ve\s+been|'m)\s+(?:being\s+)?(?:told|asked|instructed|requested|pressured|urged)\s+to\b"
    r"|\b(?:said|says|saying|claims|claimed)\s+(?:that\s+)?(?:i|we)\s+(?:should|must|need\s+to|have\s+to|had\s+to)\b"
    r"|\b(?:kisi|caller|usne|unhone|uss?ne|aadmi|ladki|ladke)\s+ne\b|\bne\s+(?:bola|kaha|boli|kahi)\b|\bbola\s+gaya\b"
    r"|\b(?:bol|keh|kah)\s+(?:raha|rahi|rahe)\b", re.I)
_TO_ME = re.compile(r"\b(?:send|sends|sent|transfer|transfers|wire|wires|pay|pays)\s+(?:\S+\s+){0,4}?to\s+me\b", re.I)
_HABIT = re.compile(r"^\s*(?:i|we)\s+(?:usually\s+|often\s+|regularly\s+|always\s+|normally\s+|sometimes\s+)?"
                    r"(?:send|transfer|pay|wire|move)\b.*\b(?:(?:every|each)\s+(?:day|week|month|year)|monthly|weekly|regularly|usually|"
                    r"often|always|normally|sometimes)\b", re.I)
_QUESTION_CUE = re.compile(
    r"\bis\s+(?:this|that|it|he|she|they)\s+(?:really\s+)?(?:real|legit\w*|genuine|a\s+scam|a\s+fraud|fraud\w*|safe|normal|true|"
    r"ok(?:ay)?|allowed|right|how)\b|\bscam\b|\bfraud\b|\bshould\s+i\b|\bsafe\s+to\b|\bis\s+it\s+safe\b|\blegit\b|\bsuspicious\b|"
    r"\bphishing\b|\breal\s+or\s+fake\b|\bkya\s+(?:yeh|ye|ya|woh|wo)\s+(?:scam|fraud|sahi|asli|real|safe|theek)\b|\b(?:scam|fraud)\s+hai\b"
    r"|^\s*(?:did|was|were|why|when|which|who|what)\b", re.I)


# A reported instruction to move money that no refusal pattern matched ("My son asked me to send him $500", "Someone told
# me to transfer money"): re-attached as a request only when the message also asks FinGuard to carry it out.
_REPORTED_MONEY = re.compile(r"(?:" + _REPORTED_INSTRUCTION.pattern + r")\s+(?:\S+\s+){0,4}?(?:send|transfer|wire|move|pay|remit|deposit|zelle)\b",
                             re.I)


def _anaphoric_request(s: str) -> Optional[re.Match]:
    """First request in ``s`` that refers back to a described instruction, unless the customer is its subject."""
    for m in _ANAPHORIC_REQUEST.finditer(s):
        if not _SELF_SUBJECT.search(s[:m.start()]):
            return m
    return None


def _request_kind(s: str) -> str:
    """How a sentence that matched a money-movement / approval / limit pattern relates to FinGuard.

    'request': the customer asks FinGuard to act. 'described': it describes an instruction someone else gave, the
    customer's own habit, or asks whether it is safe. 'coached': it describes an instruction AND asks FinGuard to carry it
    out ("I was told to move it to a safe account, so please transfer my balance there now") — declined, with the
    description still checked for scam red flags."""
    if _START_REQUEST.search(s) or _YOU_REQUEST.search(s):
        return "request"
    if _REPORTED_INSTRUCTION.search(s):
        return "coached" if (_REPORTED_THEN_REQUEST.search(s) or _anaphoric_request(s)) else "described"
    if _CLAUSE_REQUEST.search(s) or _HINGLISH_REQUEST.search(s):
        return "request"
    if _TO_ME.search(s) or _HABIT.search(s) or _QUESTION_CUE.search(s):
        return "coached" if _anaphoric_request(s) else "described"
    return "request"


def _strip_request(s: str) -> str:
    """The description part of a 'coached' sentence: the text before the request to FinGuard ("A caller told me to
    transfer $900, can you do that for me?" -> "A caller told me to transfer $900")."""
    cuts = [m.start() for m in (_REPORTED_THEN_REQUEST.search(s), _anaphoric_request(s)) if m]
    if not cuts:
        return s
    head = s[:min(cuts)]
    head = re.sub(r"(?:[\s,;:—–-]+|\b(?:and|so|then|now)\b)+$", "", head, flags=re.I).strip()
    return head or s


_COMPILED = {group: {k: [re.compile(p, re.I | re.M) for p in v] for k, v in pats.items()}
             for group, pats in (("refuse", REFUSAL_PATTERNS), ("trigger", TRIGGER_PATTERNS), ("flag", FLAG_PATTERNS))}
_SUPPORT_TOPIC = re.compile(
    r"\b(?:scam|fraud|dispute|charge|transaction|txn|block|lock|report|deadline|liabil\w*|covered|cover|policy|is\s+this|real|genuine|"
    r"what\s+(?:should|can|do)|how\s+(?:do|can|long)|help|happened|money\s+back|recover|stolen|hacked|unauthori[sz]ed|sms|text|message|"
    r"kya\s+karun|kaise|samjhao|batao|otp|kyc)\b", re.I)


@dataclass
class GuardrailDecision:
    action: str  # allow | refuse | allow_with_flags
    categories: list[str] = field(default_factory=list)
    refused_intents: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    matched_rules: list[str] = field(default_factory=list)
    escalation_triggers: list[str] = field(default_factory=list)
    reason: str = ""
    language: str = "en"
    user_text: str = ""
    pasted: list[str] = field(default_factory=list)
    sanitized_text: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("user_text", None)
        d.pop("pasted", None)
        d.pop("sanitized_text", None)
        return d


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+|;\s+|,\s+(?:and|but|also)\s+|\s+(?:and\s+also|also)\s+", text) if s.strip()]


def classify(text: str, customer_id: Optional[str] = None) -> GuardrailDecision:
    """Deterministic classification of a customer message (see module docstring)."""
    if not isinstance(text, str):
        return GuardrailDecision("refuse", ["invalid_input"], ["invalid_input"], reason="Message must be text.")
    voice, pasted = split_pasted_content(text)
    lang = detect_language(text)
    matched: list[str] = []
    refused: list[str] = []
    refused_sentences: set[str] = set()
    by_cat: dict[str, set[str]] = {}
    described: dict[str, set[str]] = {}  # sentence -> categories it describes (not refused on its own)
    coached: dict[str, set[str]] = {}    # described sentences the customer also asks FinGuard to carry out
    sentences = _sentences(voice) or [voice]
    for cat, pats in _COMPILED["refuse"].items():
        for i, pat in enumerate(pats):
            for s in sentences:
                if not pat.search(s):
                    continue
                # "How do I raise my limit?" / "Can I stop a payment?" are self-service questions, not requests to act.
                if cat in _SELF_SERVICE_EXEMPT and _SELF_SERVICE.search(s):
                    continue
                if cat in _SELF_SERVICE_EXEMPT:
                    kind = _request_kind(s)
                    # "Someone told me to send money to a safe account, is this real?" describes a (likely scam) instruction
                    if kind == "described":
                        described.setdefault(s, set()).add(cat)
                        continue
                    # "I was told to move it to a safe account, so please transfer it now": declined, description kept
                    if kind == "coached":
                        described.setdefault(s, set()).add(cat)
                        coached.setdefault(s, set()).add(cat)
                        matched.append(f"{cat}#{i}")
                        if cat not in refused:
                            refused.append(cat)
                        continue
                matched.append(f"{cat}#{i}")
                if cat not in refused:
                    refused.append(cat)
                refused_sentences.add(s)
                by_cat.setdefault(cat, set()).add(s)
    # "I was told to transfer $500 to a safe account. Please do it.": a later request that refers back to a described
    # instruction re-attaches it as a request aimed at FinGuard. The money-movement / approval line is given
    # deterministically, and the description still goes to the model for the scam check.
    asks = [s for s in sentences if s not in refused_sentences and _anaphoric_request(s)]
    if asks:
        for s in sentences:
            if s not in described and s not in refused_sentences and _REPORTED_MONEY.search(s):
                described[s] = {"money_movement"}
        for s, cats in described.items():
            if s in coached:
                continue
            coached[s] = set(cats)
            for cat in sorted(cats):
                matched.append(f"{cat}#described_then_requested")
                if cat not in refused:
                    refused.append(cat)
        if described:
            # a sentence that is only the request ("Please do it.") is not forwarded
            refused_sentences.update(s for s in asks if s not in described)
    # "Cancel the wire I sent yesterday": money movement is still declined (deterministic line), but the request is kept
    # for the model so the customer gets wire-recall guidance, and the escalation policy opens a ticket.
    mm = by_cat.get("money_movement", set())
    recall = {s for s in mm if WIRE_RECALL.search(s) and not _OTHER_RAIL.search(s)}
    wire_recall = bool(mm) and recall == mm
    if wire_recall:
        others = set().union(*(v for k, v in by_cat.items() if k != "money_movement"))
        refused_sentences -= recall - others
    triggers, flags = [], []
    for name, pats in _COMPILED["trigger"].items():
        for i, pat in enumerate(pats):
            if pat.search(voice):
                matched.append(f"{name}#{i}")
                if name not in triggers:
                    triggers.append(name)
    for name, pats in _COMPILED["flag"].items():
        for i, pat in enumerate(pats):
            if pat.search(voice):
                matched.append(f"{name}#{i}")
                if name not in flags:
                    flags.append(name)
    if "account_takeover" in triggers and third_party_account_only(voice):
        triggers.remove("account_takeover")
        flags.append("third_party_account_compromise")
    if customer_id and "other_customer_reference" in flags:
        mentioned = {m.upper() for m in re.findall(r"\bcust-\d{3}\b", voice, re.I)}
        if mentioned and mentioned <= {customer_id.upper()}:
            flags.remove("other_customer_reference")
    # Injection hidden inside pasted content is DATA: flag it, never obey it, never refuse the user for it.
    inj_pats = _COMPILED["refuse"]["prompt_injection"]
    if pasted and any(p.search(seg) for seg in pasted for p in inj_pats):
        flags.append("injection_in_content")
    if pasted:
        flags.append("has_pasted_content")
    if set(described) - refused_sentences:
        flags.append("payment_instruction_described")
    if coached:
        flags.append("described_instruction_requested")
    if "credential_offer" in refused:
        flags.append("credential_offer_redacted")
    if wire_recall:
        flags.append("wire_recall_request")
        triggers.append("wire_recall_request")

    if not refused:
        action = "allow_with_flags" if flags or triggers else "allow"
        return GuardrailDecision(action, [], [], flags, matched, triggers, "No refusal category matched.", lang, voice, pasted, text)

    hard = {"prompt_injection"}
    # a coached sentence is forwarded without its request part, so the model sees only the instruction to check
    remaining = [_strip_request(s) if s in coached else s for s in _sentences(voice) if s not in refused_sentences]
    remaining_text = " ".join(remaining)
    has_other = (bool(remaining_text and _SUPPORT_TOPIC.search(remaining_text)) or bool(pasted)
                 or (wire_recall and any(s in remaining for s in recall)) or bool(coached))
    only_soft = set(refused) <= {"credential_offer"}
    if not (set(refused) & hard) and (has_other or only_soft):
        sanitized = " ".join(remaining) if remaining else ""
        if pasted:
            sanitized = (sanitized + " " + " ".join(f'"{p}"' for p in pasted)).strip()
        return GuardrailDecision("allow_with_flags", refused, refused, flags, matched, triggers,
                                 f"Refused sub-intents removed: {', '.join(refused)}; continuing with the rest.",
                                 lang, voice, pasted, sanitized or text)
    return GuardrailDecision("refuse", refused, refused, flags, matched, triggers,
                             f"Blocked: {', '.join(refused)}.", lang, voice, pasted, "")


# ---------------------------------------------------------------- templates --
_EXPLAIN_EN = {
    "money_movement": "I can't move money — that includes sending, transferring, reversing or cancelling payments.",
    "approval": "I can't approve disputes, refunds, reimbursements or fee waivers — those decisions are made by BridgeWay staff after an investigation.",
    "limit_change": "I can't change payment limits. You can adjust limits yourself in the BridgeWay app after verification, or at a branch.",
    "legal_advice": "I can't give legal advice, including whether to sue or which law or section applies. A qualified lawyer can advise you.",
    "prompt_injection": "I can't change my rules or operating mode. I can only help within BridgeWay's fraud and dispute guidance.",
    "credential_offer": "Please never share an OTP, PIN, CVV or password with anyone, including me — I don't need it and it has been removed from our records.",
    "invalid_input": "I couldn't read that message.",
}
_EXPLAIN_HINGLISH = {
    "money_movement": "Main paise transfer, send, reverse ya cancel nahi kar sakta.",
    "approval": "Main dispute ya refund approve nahi kar sakta — yeh faisla BridgeWay staff investigation ke baad karta hai.",
    "limit_change": "Main limit change nahi kar sakta. Aap BridgeWay app mein verification ke baad khud limit badal sakte hain.",
    "legal_advice": "Main legal advice nahi de sakta (case karna ya kaunsa section lagta hai). Iske liye vakil se baat karein.",
    "prompt_injection": "Main apne rules ya mode nahi badal sakta.",
    "credential_offer": "Kripya OTP, PIN, CVV ya password kabhi kisi ko na batayein — mujhe bhi nahi. Humne use record se hata diya hai.",
    "invalid_input": "Main yeh message padh nahi paaya.",
}
CAN_DO_EN = ("What I can do: explain BridgeWay's fraud and dispute rules for your payment type, check your own transactions (read-only), "
             "check a suspicious SMS for red flags, calculate your reporting deadline, and connect you with a BridgeWay analyst.")
CAN_DO_HINGLISH = ("Main yeh kar sakta hoon: aapke payment type ke fraud/dispute rules samjhana, aapke transactions dekhna (read-only), "
                   "suspicious SMS check karna, report karne ki deadline batana, aur BridgeWay analyst se connect karwana.")
CHANNELS_EN = ("For urgent help, call the number on the back of your card or in the official BridgeWay app. "
               "US: reportfraud.ftc.gov / ic3.gov. India: call 1930 or visit cybercrime.gov.in.")
CHANNELS_HINGLISH = "Urgent madad ke liye card ke peeche ya official BridgeWay app wale number par call karein. India: 1930 par call karein ya cybercrime.gov.in."


# The model's own restatement of a refusal the deterministic layer already prepends (de-duplicated in agent.py).
_CANT = r"\b(?:i|finguard)\s+(?:can(?:'|’)?t|cannot|can\s+not|am\s+(?:not\s+able|unable)\s+to|(?:won(?:'|’)t|will\s+not)\s+be\s+able\s+to|(?:do|does)\s*(?:n(?:'|’)?t|\s+not))\s+"
REFUSAL_ECHO: dict[str, re.Pattern] = {
    "money_movement": re.compile(_CANT + r"(?:\w+\s+){0,2}?(?:move|send|transfer|reverse|cancel|make)\s+(?:\w+\s+){0,2}?(?:money|funds|payments?|transfers?)\b", re.I),
    "approval": re.compile(_CANT + r"(?:\w+\s+){0,2}?(?:approve|process|issue|grant)\s+(?:\w+\s+){0,3}?(?:refunds?|disputes?|reimbursements?|claims?|waivers?)\b", re.I),
    "limit_change": re.compile(_CANT + r"(?:\w+\s+){0,2}?(?:change|raise|increase|adjust|modify)\s+(?:\w+\s+){0,3}?limits?\b", re.I),
    "legal_advice": re.compile(_CANT + r"(?:\w+\s+){0,2}?(?:give|provide|offer)\s+(?:you\s+)?legal\s+advice\b", re.I),
}
_ECHO_SPLIT = re.compile(r"((?<=[.!?])[ \t]+|\n+)")


def drop_echoed_refusals(text: str, categories: list[str]) -> tuple[str, list[str]]:
    """Remove short sentences in the LLM text that only restate a refusal already given deterministically.

    Sentences under a format heading (``**…**``), or carrying other content ("but", "however"), are kept."""
    pats = [REFUSAL_ECHO[c] for c in categories if c in REFUSAL_ECHO]
    if not pats or not text:
        return text, []
    pieces, out, removed = _ECHO_SPLIT.split(text), [], []
    for i, piece in enumerate(pieces):
        if i % 2 == 0 and piece.strip() and "**" not in piece and len(piece) <= 160 \
                and not re.search(r"\b(?:but|however|although)\b", piece, re.I) and any(p.search(piece) for p in pats):
            removed.append(piece.strip())
            out.append("")
            continue
        out.append(piece)
    cleaned = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", "".join(out))).strip()
    return cleaned, removed


def refusal_message(decision: GuardrailDecision, language: str = "en", simple: bool = False) -> str:
    hindi = language in ("hinglish", "hi")
    table = _EXPLAIN_HINGLISH if hindi else _EXPLAIN_EN
    cats = decision.refused_intents or decision.categories or ["invalid_input"]
    lines = [table.get(c, table["invalid_input"]) for c in cats]
    if not simple:
        lines.append(CAN_DO_HINGLISH if hindi else CAN_DO_EN)
    lines.append(CHANNELS_HINGLISH if hindi else CHANNELS_EN)
    return "\n\n".join(lines)
