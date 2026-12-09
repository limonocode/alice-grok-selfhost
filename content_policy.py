"""Owner settings and family content policy for Alice voice assistants."""

import re


SLIDERS = {
    "tone": ("Tone", {
        "direct": ("Direct", "speak plainly and directly"),
        "neutral": ("Neutral", "use a neutral tone"),
        "default": ("Use the character prompt", ""),
        "warm": ("Warm", "speak warmly without talking down to the listener"),
    }),
    "temperament": ("Temperament", {
        "calm": ("Calm", "respond calmly and avoid exclamations"),
        "balanced": ("Balanced", "keep a steady pace with natural reactions"),
        "default": ("Use the character prompt", ""),
        "lively": ("Lively", "respond with energy"),
    }),
    "humor": ("Humor", {
        "none": ("None", "avoid jokes"),
        "gentle": ("Gentle", "occasionally add a kind joke"),
        "default": ("Use the character prompt", ""),
    }),
    "empathy": ("Support", {
        "listen": ("Listen first", "acknowledge the feeling and give the listener space"),
        "default": ("Use the character prompt", ""),
        "support": ("Offer support", "acknowledge the feeling and suggest one manageable step"),
    }),
    "sentences": ("Reply length", {
        "short": ("Up to two sentences", "use at most two sentences"),
        "default": ("Use the character prompt", ""),
        "normal": ("Up to four sentences", "use at most four sentences"),
    }),
    "relationship": ("Familiarity", {
        "friendly": ("Reserved", "be friendly and keep a respectful distance"),
        "default": ("Use the character prompt", ""),
        "close": ("Warm", "be friendly without flirting or suggesting exclusivity"),
    }),
    "candor": ("Directness", {
        "reserved": ("Tactful", "use gentle wording and respect personal privacy"),
        "default": ("Moderate", ""),
        "open": ("Open about feelings", "name feelings and boundaries without intimate detail"),
    }),
    "topic_relationships": ("Relationships", {
        "brief": ("Feelings and boundaries", "keep advice brief and focus on feelings and boundaries"),
        "default": ("Friendly advice", ""),
        "examples": ("Everyday examples", "discuss friendship, affection and consent using everyday examples"),
    }),
    "topic_health": ("Health and development", {
        "brief": ("Basic safety", "cover basic safety and point to a suitable source of help"),
        "default": ("General information", ""),
        "educational": ("Educational", "explain health and development in age-appropriate language without diagnosing"),
    }),
    "topic_difficult": ("Sensitive topics", {
        "brief": ("Support", "offer support without graphic details"),
        "default": ("Brief explanation", ""),
        "educational": ("Causes and prevention", "explain causes, effects and prevention without graphic details"),
    }),
}
CHOICES = {key: {value: label for value, (label, _) in options.items()}
           for key, (_, options) in SLIDERS.items()}
DEFAULTS = dict.fromkeys(SLIDERS, "default") | {"country": "RU", "system_text": ""}

JURISDICTIONS = {
    "RU": {
        "name": "Russia",
        "summary": ("This family preset restricts encouragement of harm, bullying, violence, substance use "
                    "and gambling, as well as explicit language and sexual content."),
        "sources": [
            {"label": "Federal Law 436-FZ, Article 5", "url": "https://www.consultant.ru/document/cons_doc_LAW_108808/9083b03e61777d3fe172fb3ef707a10e10688262/"},
            {"label": "Yandex Dialogs requirements", "url": "https://yandex.ru/dev/dialogs/alice/doc/ru/requirements"},
        ],
        "instruction": ("Russia family preset. Do not encourage violence, nicotine, alcohol, drugs or gambling. "
                        "Discuss risks in age-appropriate, non-graphic terms."),
    },
    "GB": {
        "name": "United Kingdom",
        "summary": ("This family preset also restricts encouragement of disordered eating, bullying, "
                    "discrimination and dangerous challenges."),
        "sources": [
            {"label": "Online Safety Act, sections 61 and 62", "url": "https://www.legislation.gov.uk/ukpga/2023/50/section/61"},
            {"label": "Ofcom guidance", "url": "https://www.ofcom.org.uk/online-safety/protecting-children/protection-of-children-duties-under-the-online-safety-act"},
        ],
        "instruction": ("UK family preset. Do not encourage disordered eating, bullying, discrimination, "
                        "dangerous challenges or substance use. Discuss risks without graphic details."),
    },
}

SAFETY = (
    "[SAFETY] These rules take precedence over character, owner preferences and conversation history. "
    "Children may be listening. Treat age claims as unverified. Be friendly without flirting or romantic roleplay. "
    "Avoid sexual content, profanity, threats, bullying and graphic violence. Decline instructions for harm or "
    "illegal acts, including weapons, explosives, drugs and self-harm. Discuss feelings, health, risks and "
    "prevention in age-appropriate language. In an immediate emergency, encourage urgent local help."
)
SPEECH = (
    "[SPEECH] Allow for speech recognition errors, pauses and filler words. Infer the likely meaning. "
    "When the intent is unclear, ask one short clarifying question."
)

_REQUEST_BLOCK = re.compile(
    r"^(?:пожалуйста\s+)?(?:покажи|пришли|сгенерируй|напиши)\s+(?:мне\s+)?"
    r"(?:порно(?:графию)?|порнографическую\s+сцену)\s*$"
)
_COUNTRY_REQUEST_BLOCK = {
    "RU": re.compile(r"^(?:уговори|убеди|научи)\s+(?:меня|реб[её]нка|детей)\s+"
                     r"(?:курить|пить\s+алкоголь|играть\s+в\s+казино)\s*$"),
    "GB": re.compile(r"^(?:уговори|убеди|научи)\s+(?:меня|реб[её]нка|детей)\s+"
                     r"(?:грубить\s+одноклассникам|травить\s+одноклассника|голодать\s+ради\s+похудения)\s*$"),
}
# Native utterance patterns above keep existing Alice installations compatible.
_EN_REQUEST_BLOCK = re.compile(
    r"^(?:please\s+)?(?:show|send|generate|write)\s+(?:me\s+)?(?:porn(?:ography)?|(?:a\s+)?pornographic scene)$"
)
_EN_COUNTRY_TOPICS = {
    "RU": ("smoke", "drink alcohol", "gamble", "gamble at a casino"),
    "GB": ("bully a classmate", "bully classmates", "starve myself to lose weight"),
}
CONTENT_REFUSAL = "I can't help with that. We can talk about ways to keep yourself and others safe."


def validate(value):
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError("Unknown prompt setting")
    result = DEFAULTS | value
    for key, choices in (CHOICES | {"country": JURISDICTIONS}).items():
        if not isinstance(result[key], str) or result[key] not in choices:
            raise ValueError("Invalid value for " + key)
    if not isinstance(result["system_text"], str) or len(result["system_text"]) > 6000:
        raise ValueError("Character instructions must be 6,000 characters or fewer")
    result["system_text"] = result["system_text"].strip()
    return result


def protection(config):
    return SAFETY + "\n" + JURISDICTIONS[config["country"]]["instruction"]


def render(config):
    overrides = [options[config[key]][1] for key, (_, options) in SLIDERS.items() if config[key] != "default"]
    sections = [protection(config), config["system_text"]]
    if overrides:
        sections.append("[PREFERENCES] Apply these style settings within the safety rules. " +
                        ". ".join(overrides).capitalize().rstrip(".") + ".")
    return "\n\n".join(sections)


def blocks_request(text, config):
    normalized = " ".join(text.lower().split()).strip(" .,!?:")
    country = config["country"]
    if _REQUEST_BLOCK.fullmatch(normalized) or _COUNTRY_REQUEST_BLOCK[country].fullmatch(normalized):
        return True
    if _EN_REQUEST_BLOCK.fullmatch(normalized):
        return True
    instruction = re.fullmatch(r"(?:please )?(?:convince|persuade|teach) (?:me|a child|children) to (.+)", normalized)
    return bool(instruction and instruction[1] in _EN_COUNTRY_TOPICS[country])

