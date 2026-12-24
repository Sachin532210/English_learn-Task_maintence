"""Roleplay scenario bank: real-life English conversations.

Each scenario is a short guided dialogue.  SAISH plays `partner`; the learner
answers in English.  Every learner turn lists `keywords` (any one counts as
staying on topic), a `hint`, a natural `model` answer, and the bot's scripted
`reply` that moves the conversation forward.
"""

from __future__ import annotations

from typing import Any

SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "cafe",
        "title": "Ordering at a café",
        "icon": "☕",
        "level": "beginner",
        "partner": "Barista",
        "aliases": ("cafe", "café", "coffee", "restaurant", "waiter", "food"),
        "setting": "You're at a busy café in the morning.",
        "goal": "Order a drink and a snack, choose a size, and pay.",
        "opening": "Hi there! Welcome to Sunny Café. What can I get for you today?",
        "turns": [
            {
                "keywords": ["coffee", "tea", "latte", "cappuccino", "chai", "espresso", "hot chocolate", "drink", "juice", "water"],
                "hint": "Say what you'd like to drink — e.g. “I'd like a cappuccino, please.”",
                "model": "I'd like a cappuccino, please.",
                "reply": "Great choice! Would you like anything to eat with that?",
            },
            {
                "keywords": ["cake", "sandwich", "cookie", "croissant", "muffin", "snack", "biscuit", "nothing", "no thanks", "just"],
                "hint": "Order a snack, or say “Nothing, thanks.”",
                "model": "Yes, I'd like a chocolate muffin, please.",
                "reply": "Sure! What size would you like, and is it for here or takeaway?",
            },
            {
                "keywords": ["large", "small", "medium", "regular", "big", "takeaway", "take away", "here", "to go"],
                "hint": "Say the size and whether it's for here or takeaway.",
                "model": "A large one, please. I'll have it here.",
                "reply": "Perfect — that's ₹250 altogether. How would you like to pay?",
            },
            {
                "keywords": ["cash", "card", "upi", "google pay", "gpay", "phonepe", "pay", "here you are", "thank"],
                "hint": "Say how you'll pay, or thank them.",
                "model": "I'll pay by UPI. Thank you!",
                "reply": "Payment received. Enjoy your coffee — have a lovely day!",
            },
        ],
        "closing": "Your order is ready at the counter. Enjoy!",
    },
    {
        "id": "shopping",
        "title": "Buying clothes at a shop",
        "icon": "🛍️",
        "level": "beginner",
        "partner": "Shop assistant",
        "aliases": ("shopping", "shop", "clothes", "store", "mall", "buy"),
        "setting": "You're shopping for clothes at a mall.",
        "goal": "Ask for an item, try your size, and buy it.",
        "opening": "Hello! Welcome to Style Street. Are you looking for something in particular?",
        "turns": [
            {
                "keywords": ["shirt", "t-shirt", "tshirt", "jeans", "jacket", "dress", "trousers", "pants", "kurta", "saree", "shoes", "looking for", "browse", "just looking"],
                "hint": "Say what you want to buy, or that you're just looking.",
                "model": "I'm looking for a blue shirt.",
                "reply": "Good choice! What size do you need?",
            },
            {
                "keywords": ["small", "medium", "large", "xl", "xxl", "size", "try", "try it", "fit", "thirty", "forty"],
                "hint": "Say your size, or ask “Can I try it on?”",
                "model": "Medium, please. Can I try it on?",
                "reply": "Here's a medium. The fitting room is on the left. How does it feel?",
            },
            {
                "keywords": ["fits", "fit", "perfect", "tight", "loose", "good", "nice", "love", "like", "too", "comfortable", "small", "big"],
                "hint": "Say how it fits — “It fits well” or “It's a bit tight.”",
                "model": "It fits perfectly, I really like it.",
                "reply": "It suits you! Would you like to take it?",
            },
            {
                "keywords": ["how much", "price", "cost", "take it", "take", "buy", "card", "cash", "upi", "pay"],
                "hint": "Ask the price or say you'll take it.",
                "model": "How much is it? I'll take it.",
                "reply": "It's ₹899. You can pay by card or UPI at the counter. Thank you for shopping with us!",
            },
        ],
        "closing": "Your shirt is packed and ready. Thanks for visiting Style Street!",
    },
    {
        "id": "interview",
        "title": "Job interview",
        "icon": "💼",
        "level": "intermediate",
        "partner": "Interviewer",
        "aliases": ("interview", "job", "office", "career", "hiring", "work"),
        "setting": "You're at a job interview for a role you really want.",
        "goal": "Introduce yourself, explain your motivation, and ask a question.",
        "opening": "Good morning! Thanks for coming in. Please, have a seat. Tell me a little about yourself.",
        "turns": [
            {
                "keywords": ["my name", "i am", "i'm", "work", "study", "graduate", "experience", "engineer", "teacher", "developer", "student", "currently", "have been", "years"],
                "hint": "Say your name, what you do, and one strength.",
                "model": "My name is Rohan. I'm a software engineer with three years of experience.",
                "reply": "Thank you. Why are you interested in this role?",
            },
            {
                "keywords": ["interest", "because", "grow", "learn", "skill", "company", "role", "challenge", "mission", "opportunity", "passionate", "matches"],
                "hint": "Give one clear reason — e.g. “The role matches my skills.”",
                "model": "I'm interested because the role matches my skills and I want to grow here.",
                "reply": "Good. Tell me about a challenge you faced at work and how you handled it.",
            },
            {
                "keywords": ["challenge", "problem", "deadline", "team", "solved", "handled", "fixed", "solution", "managed", "colleague", "project", "planned"],
                "hint": "Describe a problem and what you did — use the past tense.",
                "model": "We had a tight deadline, so I planned the work and my team finished it on time.",
                "reply": "Nice. Where do you see yourself in five years?",
            },
            {
                "keywords": ["five years", "manager", "lead", "leadership", "grow", "expert", "senior", "question", "team", "salary", "company"],
                "hint": "Share a goal, then ask one question about the company.",
                "model": "In five years I'd like to lead a small team. Could you tell me about the team I'd join?",
                "reply": "That's a great goal. We'll get back to you by Friday. Thanks for your time!",
            },
        ],
        "closing": "The interview is over — you handled it well.",
    },
    {
        "id": "doctor",
        "title": "At the doctor's",
        "icon": "🩺",
        "level": "beginner",
        "partner": "Dr. Rao",
        "aliases": ("doctor", "clinic", "hospital", "sick", "fever", "health"),
        "setting": "You're visiting a clinic because you don't feel well.",
        "goal": "Describe your symptoms, answer questions, and understand the medicine.",
        "opening": "Hello, I'm Dr. Rao. What seems to be the problem today?",
        "turns": [
            {
                "keywords": ["fever", "cough", "cold", "headache", "pain", "stomach", "throat", "tired", "hurt", "hurts", "ache", "vomit", "dizzy", "weak"],
                "hint": "Say your main problem — “I have a fever.”",
                "model": "I have a headache and a sore throat.",
                "reply": "I see. How long have you had these symptoms?",
            },
            {
                "keywords": ["day", "days", "week", "weeks", "yesterday", "since", "two", "three", "morning", "night", "last night"],
                "hint": "Say how long — “For two days.”",
                "model": "I've had it for two days.",
                "reply": "Any other symptoms, like a fever or cough? And do you have any allergies?",
            },
            {
                "keywords": ["no", "yes", "none", "allergy", "allergic", "fever", "cough", "body", "weak", "sleep", "medicine", "vomit"],
                "hint": "Answer both questions in one or two short sentences.",
                "model": "No allergies. I also have a mild fever.",
                "reply": "Thanks. I'll prescribe some medicine. Take one tablet twice a day after food.",
            },
            {
                "keywords": ["thank", "dosage", "how", "when", "understand", "twice", "food", "tablet", "medicine", "days"],
                "hint": "Ask how to take the medicine, or thank the doctor.",
                "model": "How many tablets should I take, doctor? Thank you.",
                "reply": "One tablet in the morning and one at night, for three days. Rest well and come back if the fever continues.",
            },
        ],
        "closing": "Take your medicine and rest — feel better soon!",
    },
    {
        "id": "directions",
        "title": "Asking for directions",
        "icon": "🧭",
        "level": "beginner",
        "partner": "Passer-by",
        "aliases": ("directions", "direction", "lost", "find", "map", "way"),
        "setting": "You're in a new area and your phone battery is dead.",
        "goal": "Ask for directions, check the distance, and thank the person.",
        "opening": "Excuse me, you look a little lost. Can I help you find something?",
        "turns": [
            {
                "keywords": ["where", "station", "market", "hospital", "metro", "bus", "bank", "hotel", "temple", "how do i get", "looking for", "find"],
                "hint": "Say where you want to go — “I'm looking for the metro station.”",
                "model": "Yes, please. I'm looking for the metro station.",
                "reply": "Sure! Go straight along this road, then turn left at the signal. Does that make sense?",
            },
            {
                "keywords": ["straight", "left", "right", "turn", "corner", "cross", "signal", "bridge", "again", "sorry", "repeat"],
                "hint": "Repeat the key direction, or ask them to say it again politely.",
                "model": "So I go straight and turn left at the signal?",
                "reply": "Exactly. It's on your right, next to the bank. Is it far from your hotel?",
            },
            {
                "keywords": ["far", "km", "minute", "minutes", "walk", "walking", "close", "near", "how long"],
                "hint": "Ask how far it is, or say “Thanks.”",
                "model": "Is it far from here?",
                "reply": "Not at all — it's about a ten-minute walk from here.",
            },
            {
                "keywords": ["thank", "thanks", "very much", "helpful", "great", "okay", "ok"],
                "hint": "Thank the person warmly.",
                "model": "Thank you so much for your help!",
                "reply": "You're welcome! Walk safely and have a nice day.",
            },
        ],
        "closing": "You found your way — nice asking!",
    },
    {
        "id": "hotel",
        "title": "Hotel check-in",
        "icon": "🏨",
        "level": "beginner",
        "partner": "Receptionist",
        "aliases": ("hotel", "check-in", "checkin", "reception", "stay", "room"),
        "setting": "You arrive at your hotel after a long journey.",
        "goal": "Check in, show your ID, and ask about breakfast and check-out.",
        "opening": "Good evening! Welcome to Grand Palace Hotel. Do you have a reservation with us?",
        "turns": [
            {
                "keywords": ["reservation", "booking", "booked", "yes", "name", "room", "two nights", "single", "double"],
                "hint": "Confirm your booking and give your name.",
                "model": "Yes, I have a booking under the name Sharma.",
                "reply": "Thank you, Mr. Sharma. That's a double room for two nights. May I see your ID, please?",
            },
            {
                "keywords": ["here", "id", "passport", "aadhaar", "card", "sure", "yes", "of course"],
                "hint": "Hand over your ID politely.",
                "model": "Yes, of course. Here is my ID.",
                "reply": "Thank you. Would you like a room with breakfast included?",
            },
            {
                "keywords": ["breakfast", "yes", "no", "yes please", "no thanks", "wifi", "wi-fi", "password", "check-out", "checkout", "floor", "quiet", "view"],
                "hint": "Answer about breakfast, or ask about Wi-Fi or check-out time.",
                "model": "Yes, breakfast please. What time is check-out?",
                "reply": "Breakfast is from 7 to 10 am, and check-out is at 11 am. Your room is 304 on the third floor.",
            },
            {
                "keywords": ["thank", "key", "card", "lift", "elevator", "where", "wifi", "wi-fi", "appreciate"],
                "hint": "Ask where the lift is, or say thanks.",
                "model": "Thank you! Where is the lift?",
                "reply": "The lift is just around the corner to your left. Enjoy your stay!",
            },
        ],
        "closing": "Check-in done — enjoy your stay!",
    },
    {
        "id": "taxi",
        "title": "Taking a taxi",
        "icon": "🚕",
        "level": "beginner",
        "partner": "Driver",
        "aliases": ("taxi", "cab", "auto", "uber", "ride", "drive"),
        "setting": "You need to get to the airport quickly.",
        "goal": "Tell the driver where to go, ask about time and fare, and pay.",
        "opening": "Hello! Where would you like to go?",
        "turns": [
            {
                "keywords": ["go to", "airport", "station", "market", "office", "home", "address", "hotel", "mall", "take me"],
                "hint": "Say your destination — “Please take me to the airport.”",
                "model": "Please take me to the airport, Terminal 2.",
                "reply": "Alright. It should take about 30 minutes depending on traffic. Is this your first time here?",
            },
            {
                "keywords": ["how long", "minutes", "time", "traffic", "flight", "hurry", "fast", "first time", "yes", "no"],
                "hint": "Ask how long it will take, or answer the question.",
                "model": "How long will it take with this traffic?",
                "reply": "About 40 minutes now. Do you have a flight to catch?",
            },
            {
                "keywords": ["flight", "yes", "at", "o'clock", "pm", "am", "boarding", "check-in", "time", "hurry", "catch", "in time"],
                "hint": "Tell them your flight time, or ask them to drive a little faster.",
                "model": "Yes, my flight is at 6 pm. Could you please drive a little faster?",
                "reply": "No problem, I'll take the highway — we'll get you there in time.",
            },
            {
                "keywords": ["fare", "how much", "cost", "meter", "price", "pay", "card", "cash", "upi", "change", "keep"],
                "hint": "Ask the fare or how to pay.",
                "model": "How much is the fare? Can I pay by UPI?",
                "reply": "It's ₹350. Yes, UPI or cash both work. We're here — have a safe flight!",
            },
        ],
        "closing": "You reached the airport on time!",
    },
    {
        "id": "bank",
        "title": "At the bank",
        "icon": "🏦",
        "level": "intermediate",
        "partner": "Bank officer",
        "aliases": ("bank", "account", "money", "deposit", "withdraw", "loan"),
        "setting": "You're at a bank to open a new account.",
        "goal": "Explain what you need, show your documents, and ask about charges.",
        "opening": "Good morning! Welcome to City Bank. How can I help you today?",
        "turns": [
            {
                "keywords": ["account", "open", "deposit", "withdraw", "cash", "balance", "loan", "card", "transfer", "cheque", "atm"],
                "hint": "Say what you need — “I'd like to open an account.”",
                "model": "I'd like to open a savings account, please.",
                "reply": "Sure. Do you have your ID proof and address proof with you?",
            },
            {
                "keywords": ["yes", "aadhaar", "pan", "id", "passport", "license", "documents", "have", "copy", "address", "photo"],
                "hint": "Confirm your documents, or ask what you need.",
                "model": "Yes, I have my Aadhaar card and PAN card. What else do I need?",
                "reply": "That's enough. You also need a passport-size photo. Would you like internet banking too?",
            },
            {
                "keywords": ["yes", "no", "internet", "net banking", "mobile", "atm", "debit", "card", "minimum", "balance", "charges", "fees"],
                "hint": "Answer about internet banking, or ask about charges.",
                "model": "Yes, please. Is there a minimum balance I need to keep?",
                "reply": "Yes, the minimum balance is ₹1,000 for this account. Today you'll get a debit card and net-banking details.",
            },
            {
                "keywords": ["thank", "how long", "when", "receive", "card", "sms", "appreciate", "great"],
                "hint": "Ask when you'll receive the card, or thank them.",
                "model": "When will I receive my debit card? Thank you for your help.",
                "reply": "You'll get it by post within seven working days, and an SMS once it's ready. Thank you for choosing City Bank!",
            },
        ],
        "closing": "Account opened — welcome to City Bank!",
    },
    {
        "id": "smalltalk",
        "title": "Meeting a new neighbour",
        "icon": "👋",
        "level": "beginner",
        "partner": "Priya",
        "aliases": ("smalltalk", "small talk", "neighbour", "neighbor", "meet", "introduce", "friend"),
        "setting": "A new neighbour knocks on your door to say hello.",
        "goal": "Introduce yourself, talk about your area, and make plans to meet again.",
        "opening": "Hi! I'm your new neighbour, Priya. We just moved into flat 402. How are you?",
        "turns": [
            {
                "keywords": ["hi", "hello", "fine", "good", "welcome", "nice to meet", "name", "i'm", "i am", "great", "doing well"],
                "hint": "Say hello, answer “How are you?”, and introduce yourself.",
                "model": "Hi Priya, I'm Riya. I'm doing well, thank you!",
                "reply": "Nice to meet you, Riya! How long have you been living here?",
            },
            {
                "keywords": ["year", "years", "month", "months", "moved", "since", "long", "recently", "last"],
                "hint": "Say how long you've lived here.",
                "model": "I've lived here for about two years.",
                "reply": "Oh nice! Do you like this area? And what do you do?",
            },
            {
                "keywords": ["like", "love", "quiet", "park", "market", "convenient", "work", "student", "teacher", "engineer", "job", "office"],
                "hint": "Share one thing you like about the area and what you do.",
                "model": "Yes, I love the park nearby. I work as a teacher.",
                "reply": "That's lovely! We should have tea sometime. Do you have WhatsApp?",
            },
            {
                "keywords": ["sure", "yes", "whatsapp", "number", "tea", "coffee", "would love", "meet", "invite", "see you"],
                "hint": "Say you'd love to meet again.",
                "model": "Sure! I'd love to have tea sometime. See you soon!",
                "reply": "Great, I'll message you on WhatsApp. See you soon, Riya!",
            },
        ],
        "closing": "You made a new friend in the building!",
    },
    {
        "id": "airport",
        "title": "Airport check-in",
        "icon": "✈️",
        "level": "intermediate",
        "partner": "Check-in agent",
        "aliases": ("airport", "flight", "checkin", "check-in", "plane", "fly", "luggage"),
        "setting": "You're at the airport check-in counter for your flight.",
        "goal": "Hand over your documents, check a bag, and find your gate.",
        "opening": "Good afternoon! May I see your passport and ticket for check-in, please?",
        "turns": [
            {
                "keywords": ["here", "passport", "ticket", "yes", "sure", "of course", "boarding pass", "documents"],
                "hint": "Hand over your documents politely.",
                "model": "Yes, of course. Here are my passport and ticket.",
                "reply": "Thank you. Are you checking any bags today?",
            },
            {
                "keywords": ["one", "two", "bag", "bags", "suitcase", "check in", "checking", "hand luggage", "cabin", "no", "carry", "yes"],
                "hint": "Say how many bags you're checking.",
                "model": "Yes, one suitcase to check in, please.",
                "reply": "Please place it on the scale. It's 23 kg, so that's fine. Would you like a window or an aisle seat?",
            },
            {
                "keywords": ["window", "aisle", "middle", "any", "no preference", "front", "exit", "legroom", "please"],
                "hint": "Choose a seat — “A window seat, please.”",
                "model": "A window seat, please.",
                "reply": "Done — 14A, a window seat. Did you pack your bag yourself, and are you carrying any liquids?",
            },
            {
                "keywords": ["yes", "no", "myself", "liquids", "no liquids", "gate", "boarding", "time", "where", "thank"],
                "hint": "Answer, and ask which gate it is.",
                "model": "Yes, I packed it myself and there are no liquids. Which gate is it?",
                "reply": "Security is to your left and your flight departs from Gate 7 at 4:30 pm. Have a pleasant flight!",
            },
        ],
        "closing": "Checked in — have a pleasant flight!",
    },
]

_BY_ID: dict[str, dict[str, Any]] = {s["id"]: s for s in SCENARIOS}


def get_scenario(scenario_id: str | None) -> dict[str, Any] | None:
    if not scenario_id:
        return None
    return _BY_ID.get(scenario_id)


def find_scenario(query: str | None) -> dict[str, Any] | None:
    """Resolve "1", "cafe", "job interview", "doctor" … to a scenario."""
    q = (query or "").strip().lower().strip(" .!?,#")
    if not q:
        return None
    if q.isdigit():
        idx = int(q) - 1
        if 0 <= idx < len(SCENARIOS):
            return SCENARIOS[idx]
        return None
    compact = q.replace("-", " ").replace("_", " ")
    for s in SCENARIOS:
        if compact == s["id"] or compact == s["title"].lower():
            return s
        if any(compact == a for a in s.get("aliases", ())):
            return s
    # partial match on title words / aliases (>= 4 chars so "go" doesn't match)
    for s in SCENARIOS:
        names = [s["id"], *s.get("aliases", ())] + s["title"].lower().split()
        if any(len(n) >= 4 and (n in compact or compact in n) for n in names):
            return s
    return None
