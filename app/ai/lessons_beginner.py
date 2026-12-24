"""Beginner (A1–A2) lessons: 10 days of grammar, vocabulary, sentences and speaking."""

from __future__ import annotations

LESSONS: list[dict] = [
    {
        "topic": "Present simple: habits and facts",
        "concept": "Use the present simple for habits, routines and facts. Add -s or -es to the verb with he, she and it. Use do/does for questions and don't/doesn't for negatives.",
        "examples": ["She drinks tea every morning.", "They don't watch TV on weekdays."],
        "grammar": [
            {
                "prompt": "Riya ___ to college by bus every day.",
                "options": ["go", "goes", "going", "gone"],
                "answer": "B",
                "explanation": "Riya = she, so the verb takes -es: 'goes'.",
            },
            {
                "prompt": "___ your parents live in Delhi?",
                "options": ["Do", "Does", "Is", "Are"],
                "answer": "A",
                "explanation": "Use 'Do' with plural subjects like 'your parents': 'Do your parents live in Delhi?'",
            },
        ],
        "vocab": [
            {"word": "commute", "meaning": "to travel regularly between home and work", "example": "I commute to work by metro."},
            {"word": "eager", "meaning": "very keen and excited to do something", "example": "She is eager to learn English."},
            {"word": "routine", "meaning": "the usual order in which you do things every day", "example": "My morning routine starts with a cup of tea."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'eager' correctly?",
            "options": [
                "I am eager for finish my homework.",
                "She is eager to join the new class.",
                "He eager to play cricket every evening.",
                "They are eager of going to the market.",
            ],
            "answer": "B",
            "explanation": "'Eager' means very keen. The pattern is 'eager to + verb': 'She is eager to join the new class.'",
        },
        "sentence": {
            "prompt": "Write one sentence about your daily routine using 'commute' in the present simple.",
            "target": "commute",
            "hint": "Example: I commute to the office by metro every morning.",
        },
        "speaking": {
            "prompt": "Tell me about your morning routine in 3–4 sentences.",
            "tip": "Use present-simple verbs: wake up, brush, have, leave, reach.",
        },
    },
    {
        "topic": "Present continuous: actions happening now",
        "concept": "Use am/is/are + verb-ing for actions happening now or around this time: 'I am reading a book.' Choose am/is/are to match the subject.",
        "examples": ["She is talking on the phone right now.", "We are not watching TV at the moment."],
        "grammar": [
            {
                "prompt": "Look! The children ___ in the garden.",
                "options": ["play", "plays", "are playing", "is playing"],
                "answer": "C",
                "explanation": "'Look!' signals an action happening now, and 'the children' is plural: 'are playing'.",
            },
            {
                "prompt": "My father ___ tea at the moment.",
                "options": ["is making", "makes", "make", "are making"],
                "answer": "A",
                "explanation": "'At the moment' means now. With the singular subject 'my father', use 'is making'.",
            },
        ],
        "vocab": [
            {"word": "borrow", "meaning": "to take and use something that belongs to someone else, then give it back", "example": "Can I borrow your pen for a minute?"},
            {"word": "available", "meaning": "free to be used or free to meet someone", "example": "The doctor is available after 5 pm."},
            {"word": "hurry", "meaning": "to move or act quickly", "example": "I am in a hurry, so I can't stop now."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'borrow' correctly?",
            "options": [
                "Can I borrow your umbrella until evening?",
                "Please borrow me your bike for an hour.",
                "She borrowed to me her notes.",
                "I want to borrow with your car.",
            ],
            "answer": "A",
            "explanation": "You borrow something from someone and give it back later. You don't 'borrow me' something — that would be 'lend'.",
        },
        "sentence": {
            "prompt": "Write one sentence about what you are doing right now, using 'hurry'.",
            "target": "hurry",
            "forms": ["hurry", "hurrying", "hurried", "hurries"],
            "hint": "Example: I am in a hurry because I am late for office.",
        },
        "speaking": {
            "prompt": "Describe what people around you are doing right now in 3–4 sentences.",
            "tip": "Use am/is/are + verb-ing: She is reading, they are talking…",
        },
    },
    {
        "topic": "Past simple: regular verbs (-ed)",
        "concept": "Use the past simple for finished actions in the past. For regular verbs, add -ed to the base verb. For negatives and questions, use did/didn't + base verb.",
        "examples": ["I visited my aunt last Sunday.", "She didn't call me yesterday."],
        "grammar": [
            {
                "prompt": "We ___ the match on TV last night.",
                "options": ["watch", "watched", "watching", "are watching"],
                "answer": "B",
                "explanation": "Use the past simple with 'last night': 'watched'.",
            },
            {
                "prompt": "Which sentence is correct?",
                "options": [
                    "Did you watched the movie?",
                    "Did you watch the movie?",
                    "Did you watching the movie?",
                    "Do you watched the movie?",
                ],
                "answer": "B",
                "explanation": "After 'did', use the base verb: 'Did you watch…?' The -ed ending is already inside 'did'.",
            },
        ],
        "vocab": [
            {"word": "attend", "meaning": "to go to a class, meeting or event", "example": "I attended a workshop last Saturday."},
            {"word": "deliver", "meaning": "to take goods, letters or packages to a place", "example": "The courier delivered the parcel yesterday."},
            {"word": "arrive", "meaning": "to reach a place", "example": "We arrived at the station on time."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'deliver' correctly?",
            "options": [
                "She deliver the parcel an hour ago.",
                "The shop delivered the furniture yesterday.",
                "They are delivered the letters this morning.",
                "He delivered not the message.",
            ],
            "answer": "B",
            "explanation": "'Deliver' means to bring something to a place. In the past simple we say 'delivered': 'The shop delivered the furniture yesterday.'",
        },
        "sentence": {
            "prompt": "Write one sentence about yesterday using 'attend' in the past simple.",
            "target": "attend",
            "hint": "Example: I attended an online class yesterday evening.",
        },
        "speaking": {
            "prompt": "Tell me three things you did yesterday.",
            "tip": "Use regular past verbs: watched, cooked, walked, studied, called.",
        },
    },
    {
        "topic": "Past simple: irregular verbs",
        "concept": "Many common verbs are irregular in the past simple: go → went, come → came, eat → ate, buy → bought, see → saw, have → had, do → did. Learn them as pairs and use the base verb after 'didn't'.",
        "examples": ["I went to the market in the evening.", "She bought a new phone last week."],
        "grammar": [
            {
                "prompt": "Yesterday, I ___ my old friend at the supermarket.",
                "options": ["meet", "met", "meeted", "meeting"],
                "answer": "B",
                "explanation": "'Meet' is irregular: meet → met.",
            },
            {
                "prompt": "Which sentence is correct?",
                "options": [
                    "She didn't went to office.",
                    "She didn't go to office.",
                    "She didn't gone to office.",
                    "She not went to office.",
                ],
                "answer": "B",
                "explanation": "After 'didn't', use the base verb: 'didn't go'.",
            },
        ],
        "vocab": [
            {"word": "spend", "meaning": "to use money or time for something", "example": "I spend too much on tea and snacks."},
            {"word": "reply", "meaning": "to answer someone", "example": "He replied to my message within a minute."},
            {"word": "forget", "meaning": "to fail to remember something", "example": "Don't forget to lock the door."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'spend' correctly?",
            "options": [
                "I spended ₹500 on books yesterday.",
                "We spent the whole evening at home.",
                "She spends her holidays in Goa last week.",
                "They were spent a lot of money on the trip.",
            ],
            "answer": "B",
            "explanation": "'Spend' is irregular: spend → spent. 'We spent the whole evening at home' is correct.",
        },
        "sentence": {
            "prompt": "Write one sentence about last weekend using 'spend' in the past simple.",
            "target": "spend",
            "forms": ["spend", "spent", "spends", "spending"],
            "hint": "Example: I spent the weekend with my cousins.",
        },
        "speaking": {
            "prompt": "Tell me about a trip you took in the past in 3–4 sentences.",
            "tip": "Use irregular past verbs: went, saw, ate, took, had.",
        },
    },
    {
        "topic": "Articles: a, an, the",
        "concept": "Use 'a' or 'an' for something mentioned for the first time: 'a' before consonant sounds, 'an' before vowel sounds. Use 'the' for something specific or already mentioned.",
        "examples": ["I bought an apple and a banana.", "The apple was very sweet."],
        "grammar": [
            {
                "prompt": "She is ___ engineer at a software company.",
                "options": ["a", "an", "the", "no article"],
                "answer": "B",
                "explanation": "'Engineer' starts with a vowel sound, so use 'an'.",
            },
            {
                "prompt": "I saw ___ dog in the park. ___ dog was very friendly.",
                "options": ["a / The", "the / A", "an / The", "the / The"],
                "answer": "A",
                "explanation": "First mention uses 'a'. When we talk about the same dog again, use 'the'.",
            },
        ],
        "vocab": [
            {"word": "receipt", "meaning": "a piece of paper that shows you have paid for something", "example": "Keep the receipt in case you want to return the shirt."},
            {"word": "discount", "meaning": "a reduction in the usual price", "example": "The shop is offering a 20% discount on shoes."},
            {"word": "customer", "meaning": "a person who buys goods or services from a shop", "example": "The customer asked for a refund."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'discount' correctly?",
            "options": [
                "They gave me a discount of ₹100 on the bill.",
                "I discount the shop to buy milk.",
                "The price is discount because of the sale.",
                "She discounted me to join the class.",
            ],
            "answer": "A",
            "explanation": "A discount is a reduction in price: 'a discount of ₹100' or 'a 20% discount'.",
        },
        "sentence": {
            "prompt": "Write one sentence using 'receipt' with the correct article (a, an or the).",
            "target": "receipt",
            "hint": "Example: I kept the receipt for the new TV.",
        },
        "speaking": {
            "prompt": "Tell me about something you bought recently. What was it, and how much was it?",
            "tip": "Use articles: a new phone, an hour, the bill…",
        },
    },
    {
        "topic": "There is / There are, prepositions of place",
        "concept": "Use 'there is' with singular nouns and 'there are' with plural nouns. Prepositions like in, on, under, between and next to tell us where things are.",
        "examples": ["There is a small park near my house.", "There are two chairs in the room."],
        "grammar": [
            {
                "prompt": "There ___ three books on the table.",
                "options": ["is", "are", "has", "have"],
                "answer": "B",
                "explanation": "'Three books' is plural, so use 'there are'.",
            },
            {
                "prompt": "The cat is hiding ___ the bed.",
                "options": ["under", "on", "at", "of"],
                "answer": "A",
                "explanation": "If the cat is hiding, it is below the bed: 'under the bed'.",
            },
        ],
        "vocab": [
            {"word": "nearby", "meaning": "not far away", "example": "There is a good tea shop nearby."},
            {"word": "empty", "meaning": "with nothing inside", "example": "The bottle is empty."},
            {"word": "corner", "meaning": "the point where two streets or walls meet", "example": "The pharmacy is at the corner of our street."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'empty' correctly?",
            "options": [
                "The bottle is empty, so please fill it.",
                "My stomach is empty because I ate a lot.",
                "He empty the bin every morning.",
                "The room was empty with furniture.",
            ],
            "answer": "A",
            "explanation": "'Empty' means having nothing inside: 'The bottle is empty.' (For a bin we say 'He empties the bin every morning.')",
        },
        "sentence": {
            "prompt": "Write one sentence about your room using 'corner' and a preposition (in, on, under, next to).",
            "target": "corner",
            "hint": "Example: There is a small table in the corner of my room.",
        },
        "speaking": {
            "prompt": "Describe the room you are sitting in right now.",
            "tip": "Use 'There is / There are' and prepositions: on the wall, next to the window, under the fan.",
        },
    },
    {
        "topic": "Countable and uncountable nouns: some, any, much, many",
        "concept": "Countable nouns can be counted (one book, two books). Uncountable nouns cannot (water, rice, money, advice). Use 'many' with countable nouns and 'much' with uncountable nouns. Use 'some' in positive sentences and 'any' in negatives and questions.",
        "examples": ["There isn't much sugar left.", "There are many shops on this street."],
        "grammar": [
            {
                "prompt": "How ___ money do you have in your wallet?",
                "options": ["many", "much", "some", "few"],
                "answer": "B",
                "explanation": "'Money' is uncountable, so use 'how much'.",
            },
            {
                "prompt": "I need ___ advice about changing my job.",
                "options": ["an", "many", "some", "a few"],
                "answer": "C",
                "explanation": "'Advice' is uncountable, so use 'some advice' — not 'an advice' or 'many advice'.",
            },
        ],
        "vocab": [
            {"word": "budget", "meaning": "a plan for how much money you can spend", "example": "I set a monthly budget for food and transport."},
            {"word": "expensive", "meaning": "costing a lot of money", "example": "That restaurant is too expensive for a quick lunch."},
            {"word": "afford", "meaning": "to have enough money to pay for something", "example": "I can't afford a new phone right now."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'afford' correctly?",
            "options": [
                "I can't afford to buy a car right now.",
                "She afford a new dress every month.",
                "We can't afford for a holiday this year.",
                "They afford not to pay the fee.",
            ],
            "answer": "A",
            "explanation": "'Afford' is usually followed by 'to + verb' and is common with can/could: 'I can't afford to buy a car right now.'",
        },
        "sentence": {
            "prompt": "Write one sentence about your monthly budget using 'afford'.",
            "target": "afford",
            "hint": "Example: I can't afford to eat out every day, so I cook at home.",
        },
        "speaking": {
            "prompt": "What do you spend too much money on, and what could you spend less on?",
            "tip": "Use 'too much' with uncountable nouns (too much money) and 'too many' with countable nouns (too many snacks).",
        },
    },
    {
        "topic": "Future: going to and will",
        "concept": "Use 'be going to' for plans you have already decided, and 'will' for predictions, promises or decisions made at the moment of speaking.",
        "examples": ["I am going to visit my parents this weekend.", "Don't worry, I will help you."],
        "grammar": [
            {
                "prompt": "We ___ a party for my sister's birthday next Saturday. We have already booked the hall.",
                "options": ["are going to have", "will have", "have", "had"],
                "answer": "A",
                "explanation": "The plan is already decided (the hall is booked), so use 'are going to have'.",
            },
            {
                "prompt": "Those clouds look dark. It ___ rain.",
                "options": ["is going to", "will be", "would", "is"],
                "answer": "A",
                "explanation": "We use 'be going to' for a prediction based on what we can see now: 'It is going to rain.'",
            },
        ],
        "vocab": [
            {"word": "postpone", "meaning": "to move an event to a later time or date", "example": "We had to postpone the meeting to Friday."},
            {"word": "prepare", "meaning": "to get ready for something", "example": "I am preparing for my English test."},
            {"word": "deadline", "meaning": "the latest time or date by which something must be finished", "example": "The deadline for the assignment is Monday."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'postpone' correctly?",
            "options": [
                "The match was postponed because of heavy rain.",
                "They postponed to play the match.",
                "We postpone the meeting for last week.",
                "She postponed with the exam.",
            ],
            "answer": "A",
            "explanation": "'Postpone' means to move something to a later time: 'The match was postponed because of heavy rain.'",
        },
        "sentence": {
            "prompt": "Write one sentence about a plan for this weekend using 'going to' and 'prepare'.",
            "target": "prepare",
            "hint": "Example: I am going to prepare a special dinner for my family on Sunday.",
        },
        "speaking": {
            "prompt": "What are you going to do this weekend? Tell me three plans.",
            "tip": "Use 'be going to': I am going to visit…, we are going to watch…",
        },
    },
    {
        "topic": "Comparatives and superlatives",
        "concept": "Use comparatives (-er / more) to compare two things, and superlatives (-est / the most) to compare three or more. Short adjectives take -er/-est; longer adjectives take more/the most.",
        "examples": ["My new phone is faster than my old one.", "This is the most interesting book I have read."],
        "grammar": [
            {
                "prompt": "This route is ___ than the one we took yesterday.",
                "options": ["short", "shorter", "shortest", "more short"],
                "answer": "B",
                "explanation": "Compare two routes: use the comparative 'shorter' with 'than'.",
            },
            {
                "prompt": "Bengaluru is one of ___ cities in India.",
                "options": ["the most expensive", "more expensive", "most expensive", "the more expensive"],
                "answer": "A",
                "explanation": "'One of the' needs a superlative: 'one of the most expensive cities'.",
            },
        ],
        "vocab": [
            {"word": "convenient", "meaning": "easy to use or suitable for your needs", "example": "Paying by UPI is very convenient."},
            {"word": "crowded", "meaning": "full of people", "example": "The market is always crowded on Sundays."},
            {"word": "efficient", "meaning": "working well without wasting time or energy", "example": "The new metro line is fast and efficient."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'convenient' correctly?",
            "options": [
                "Online shopping is convenient because it saves time.",
                "I am convenient to meet you tomorrow.",
                "This shop is convenient for buy vegetables.",
                "She convenient lives near the station.",
            ],
            "answer": "A",
            "explanation": "'Convenient' describes something that is easy to use or fits your needs: 'Online shopping is convenient.'",
        },
        "sentence": {
            "prompt": "Write one sentence comparing two things in your city using 'convenient'.",
            "target": "convenient",
            "hint": "Example: The metro is more convenient than the bus during rush hour.",
        },
        "speaking": {
            "prompt": "Compare your city with another city you have visited.",
            "tip": "Use comparatives: bigger than, more crowded than, cheaper than…",
        },
    },
    {
        "topic": "Modals: can, could, should",
        "concept": "Use 'can' for ability and informal requests, 'could' for polite requests and past ability, and 'should' for advice. The verb after a modal is always the base form.",
        "examples": ["I can speak three languages.", "You should drink more water."],
        "grammar": [
            {
                "prompt": "You look tired. You ___ take some rest.",
                "options": ["should", "can", "are", "will to"],
                "answer": "A",
                "explanation": "We use 'should' to give advice: 'You should take some rest.'",
            },
            {
                "prompt": "___ you please send me the address?",
                "options": ["Could", "Should", "Are", "Do"],
                "answer": "A",
                "explanation": "'Could you please…?' is a polite way to make a request.",
            },
        ],
        "vocab": [
            {"word": "recommend", "meaning": "to suggest that something is good or suitable", "example": "I recommend this restaurant for its fresh food."},
            {"word": "improve", "meaning": "to become better or make something better", "example": "Reading daily will improve your English."},
            {"word": "practice", "meaning": "regular activity that you do to get better at something", "example": "Daily practice is the key to speaking English well."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'recommend' correctly?",
            "options": [
                "Can you recommend a good book for beginners?",
                "I recommend to visit this place.",
                "He recommended for a good doctor.",
                "We recommend you the new restaurant.",
            ],
            "answer": "A",
            "explanation": "'Recommend' means to suggest something good: 'Can you recommend a good book?' You can also say 'I recommend visiting this place.'",
        },
        "sentence": {
            "prompt": "Write one sentence giving a friend advice using 'should' and 'practice'.",
            "target": "practice",
            "forms": ["practice", "practices", "practiced", "practicing", "practise", "practising"],
            "hint": "Example: You should practice speaking English for ten minutes every day.",
        },
        "speaking": {
            "prompt": "What should a person do to improve their English? Give three suggestions.",
            "tip": "Use 'should' + base verb: They should listen…, they should read…",
        },
    },
]
