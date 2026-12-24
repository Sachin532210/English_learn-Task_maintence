"""Intermediate (B1–B2) lessons: 10 days of grammar, vocabulary, sentences and speaking."""

from __future__ import annotations

LESSONS: list[dict] = [
    {
        "topic": "Past simple vs present perfect",
        "concept": "Use the past simple for finished actions at a known past time (yesterday, last week, in 2023). Use the present perfect (have/has + past participle) when the time is not mentioned or when the past action matters now.",
        "examples": ["I saw that movie last week.", "I have seen that movie three times."],
        "grammar": [
            {
                "prompt": "I ___ my keys. I can't find them anywhere.",
                "options": ["lost", "have lost", "lose", "was losing"],
                "answer": "B",
                "explanation": "The result matters now (I can't find them), so use the present perfect: 'have lost'.",
            },
            {
                "prompt": "She ___ to Singapore in 2023.",
                "options": ["has gone", "went", "has been going", "goes"],
                "answer": "B",
                "explanation": "'In 2023' is a finished past time, so use the past simple: 'went'.",
            },
        ],
        "vocab": [
            {"word": "accomplish", "meaning": "to succeed in doing or finishing something after effort", "example": "She accomplished all her goals for the year."},
            {"word": "delay", "meaning": "a situation in which something happens later than planned", "example": "The train arrived after a delay of twenty minutes."},
            {"word": "relevant", "meaning": "closely connected to the subject or situation", "example": "Please share only the relevant details in the email."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'relevant' correctly?",
            "options": [
                "Please keep your answer relevant to the question.",
                "This document is not relevant with our project.",
                "She is relevant to join the meeting.",
                "The details are relevant of the case.",
            ],
            "answer": "A",
            "explanation": "'Relevant' means connected to what is being discussed, and it is followed by 'to': 'relevant to the question'.",
        },
        "sentence": {
            "prompt": "Write one sentence about something you have achieved using the present perfect and 'accomplish'.",
            "target": "accomplish",
            "hint": "Example: I have accomplished my goal of finishing this course.",
        },
        "speaking": {
            "prompt": "Tell me about two things you have done this week and one thing you did last month.",
            "tip": "Present perfect for unfinished time (this week): I have… Past simple for finished time (last month): I…",
        },
    },
    {
        "topic": "Present perfect continuous (for and since)",
        "concept": "Use the present perfect continuous (have/has been + verb-ing) for actions that started in the past and are still continuing, or have just stopped but still matter. Use 'for' with a length of time and 'since' with a starting point.",
        "examples": ["I have been learning English for two years.", "She has been working here since 2022."],
        "grammar": [
            {
                "prompt": "I ___ this book for two weeks, and I'm still enjoying it.",
                "options": ["have been reading", "read", "am reading", "have read"],
                "answer": "A",
                "explanation": "The action started two weeks ago and is still continuing, so use the present perfect continuous: 'have been reading'.",
            },
            {
                "prompt": "They have been living in Pune ___ 2019.",
                "options": ["for", "since", "from", "before"],
                "answer": "B",
                "explanation": "Use 'since' with a starting point: 'since 2019'.",
            },
        ],
        "vocab": [
            {"word": "consistent", "meaning": "behaving or happening in the same way over time", "example": "Consistent practice is more important than long study sessions."},
            {"word": "gradually", "meaning": "slowly, over a period of time", "example": "My confidence in speaking English is gradually improving."},
            {"word": "fluent", "meaning": "able to speak or write a language easily and well", "example": "She is fluent in English and Hindi."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'consistent' correctly?",
            "options": [
                "He has made consistent progress in his English classes.",
                "She is consistent to study every morning.",
                "I consistent practise speaking every day.",
                "They are consistent with win the match.",
            ],
            "answer": "A",
            "explanation": "'Consistent' means regular and steady over time: 'consistent progress', 'consistent practice'.",
        },
        "sentence": {
            "prompt": "Write one sentence about something you have been doing for a long time, using 'gradually'.",
            "target": "gradually",
            "hint": "Example: I have been exercising regularly, and I am gradually feeling stronger.",
        },
        "speaking": {
            "prompt": "What have you been doing to improve your English, and for how long?",
            "tip": "Use 'I have been + verb-ing for/since…' in your answer.",
        },
    },
    {
        "topic": "First conditional",
        "concept": "Use the first conditional for real and possible future situations: If + present simple, will + base verb. Use the present simple after 'if', not 'will'.",
        "examples": ["If you study regularly, you will pass the exam.", "If it rains, we will stay at home."],
        "grammar": [
            {
                "prompt": "If you ___ your best, you will get good results.",
                "options": ["will give", "give", "gave", "are giving"],
                "answer": "B",
                "explanation": "After 'if' in a first conditional, use the present simple: 'If you give your best…'",
            },
            {
                "prompt": "If the meeting starts late, I ___ my train.",
                "options": ["will miss", "would miss", "missed", "would have missed"],
                "answer": "A",
                "explanation": "The result clause of a first conditional uses 'will + base verb': 'I will miss my train.'",
            },
        ],
        "vocab": [
            {"word": "opportunity", "meaning": "a situation that makes it possible to do something", "example": "This internship is a great opportunity to learn."},
            {"word": "apply", "meaning": "to make a formal request for a job, course or permission", "example": "I plan to apply for the new course next week."},
            {"word": "confident", "meaning": "sure about your abilities and qualities", "example": "Practising every day made her more confident in interviews."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'opportunity' correctly?",
            "options": [
                "The workshop gave me an opportunity to practise my English.",
                "I opportunity to meet the manager yesterday.",
                "She is opportunity to work with them.",
                "There is an opportunity for learn new skills.",
            ],
            "answer": "A",
            "explanation": "'An opportunity to do something' is the usual pattern: 'an opportunity to practise my English'.",
        },
        "sentence": {
            "prompt": "Write one sentence with 'If…' about improving your English, using 'opportunity'.",
            "target": "opportunity",
            "hint": "Example: If I get this opportunity, I will practise speaking with native speakers.",
        },
        "speaking": {
            "prompt": "What will you do if you get a day off tomorrow?",
            "tip": "Use 'If + present simple, will + base verb': If I get a day off, I will…",
        },
    },
    {
        "topic": "Second conditional",
        "concept": "Use the second conditional for unreal or unlikely present or future situations: If + past simple, would + base verb. With 'be', use 'were' for all subjects.",
        "examples": ["If I had more time, I would learn a new language.", "If I were you, I would take that offer."],
        "grammar": [
            {
                "prompt": "If I ___ enough money, I would buy a house near the beach.",
                "options": ["have", "had", "will have", "would have"],
                "answer": "B",
                "explanation": "The second conditional uses the past simple after 'if': 'If I had enough money…'",
            },
            {
                "prompt": "If she ___ closer to the office, she wouldn't have to take the bus.",
                "options": ["lives", "lived", "will live", "would live"],
                "answer": "B",
                "explanation": "For an unreal present situation, use the past simple: 'If she lived closer…'",
            },
        ],
        "vocab": [
            {"word": "hesitate", "meaning": "to pause before saying or doing something because you are unsure", "example": "Don't hesitate to ask questions during the lesson."},
            {"word": "alternative", "meaning": "another thing or way that can be used instead", "example": "The metro is a cheap alternative to taking a cab."},
            {"word": "worth", "meaning": "useful or good enough for the time or money spent", "example": "This book is worth reading twice."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'hesitate' correctly?",
            "options": [
                "Please don't hesitate to ask if you need help.",
                "She hesitated to answering the question.",
                "I hesitate about that he is right.",
                "He was hesitate to call me.",
            ],
            "answer": "A",
            "explanation": "'Hesitate' means to pause because you are unsure. 'Don't hesitate to ask' is a common polite phrase.",
        },
        "sentence": {
            "prompt": "Write one sentence with 'If I had…, I would…' using 'alternative'.",
            "target": "alternative",
            "hint": "Example: If I had a bicycle, I would use it as an alternative to the bus.",
        },
        "speaking": {
            "prompt": "If you could live in any city in the world, where would you live and why?",
            "tip": "Use the second conditional: If I could live anywhere, I would choose… because…",
        },
    },
    {
        "topic": "Passive voice: present and past simple",
        "concept": "In the passive voice, the object of the action becomes the focus: be + past participle. Use 'is/are + past participle' for the present simple and 'was/were + past participle' for the past simple.",
        "examples": ["English is spoken all over the world.", "The letter was sent yesterday."],
        "grammar": [
            {
                "prompt": "This bridge ___ in 1996.",
                "options": ["built", "was built", "is built", "has built"],
                "answer": "B",
                "explanation": "The bridge receives the action, and 1996 is a finished past time, so use the past passive: 'was built'.",
            },
            {
                "prompt": "The report ___ by the team every Friday.",
                "options": ["is checked", "was checked", "checked", "checks"],
                "answer": "A",
                "explanation": "'Every Friday' describes a regular present action, so use the present passive: 'is checked'.",
            },
        ],
        "vocab": [
            {"word": "ensure", "meaning": "to make sure that something happens", "example": "Please ensure that the door is locked before you leave."},
            {"word": "submit", "meaning": "to give or send a document to someone for review", "example": "You must submit the assignment before the deadline."},
            {"word": "verify", "meaning": "to check that something is true or correct", "example": "We need to verify the details before making the payment."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'verify' correctly?",
            "options": [
                "Could you please verify the spelling of my name?",
                "She verified to the bank account.",
                "He verified about the news yesterday.",
                "I need to verify that is the price correct.",
            ],
            "answer": "A",
            "explanation": "'Verify' means to check that something is true or correct: 'verify the spelling', 'verify the details'.",
        },
        "sentence": {
            "prompt": "Write one sentence in the passive voice using 'submit'.",
            "target": "submit",
            "hint": "Example: The form must be submitted before Friday.",
        },
        "speaking": {
            "prompt": "Describe a process you follow at work or college, using at least one passive sentence.",
            "tip": "Passive structure: is/are + past participle — 'The files are checked daily.'",
        },
    },
    {
        "topic": "Reported speech: statements",
        "concept": "When we report what someone said, we usually move the tense one step back: present simple → past simple, past simple → past perfect, will → would. Pronouns and time words change too.",
        "examples": [
            "\"I am tired,\" she said. → She said that she was tired.",
            "\"I will call you tomorrow,\" he told me. → He told me he would call me the next day.",
        ],
        "grammar": [
            {
                "prompt": "\"I like this song,\" Ravi said. → Ravi said that he ___ that song.",
                "options": ["likes", "liked", "has liked", "is liking"],
                "answer": "B",
                "explanation": "Move the present simple 'like' one step back to the past simple 'liked'.",
            },
            {
                "prompt": "\"We will visit you next week,\" they told me. → They told me they ___ me the following week.",
                "options": ["will visit", "would visit", "visited", "are visiting"],
                "answer": "B",
                "explanation": "'Will' becomes 'would' in reported speech.",
            },
        ],
        "vocab": [
            {"word": "mention", "meaning": "to say or write something briefly without giving many details", "example": "She mentioned that the meeting had been moved."},
            {"word": "clarify", "meaning": "to make something easier to understand by explaining it", "example": "Could you clarify the last point in your email?"},
            {"word": "acknowledge", "meaning": "to admit or accept that something is true", "example": "He acknowledged that he had made a mistake."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'clarify' correctly?",
            "options": [
                "Could you clarify what you meant by 'urgent'?",
                "She clarified me the rules.",
                "I need to clarify about the payment date.",
                "Please clarify that what is the price.",
            ],
            "answer": "A",
            "explanation": "'Clarify' means to make something clear: 'clarify what you meant', 'clarify the rules'.",
        },
        "sentence": {
            "prompt": "Write a sentence reporting something a friend said, using 'mention'.",
            "target": "mention",
            "hint": "Example: My friend mentioned that she was planning to change her job.",
        },
        "speaking": {
            "prompt": "Tell me about something a friend or colleague told you recently. Report what they said.",
            "tip": "Use reported speech: He said that…, she told me that she would…",
        },
    },
    {
        "topic": "Relative clauses: who, which, that, whose, where",
        "concept": "Relative clauses give more information about a noun. Use 'who' for people, 'which' for things, 'whose' for possession, 'where' for places, and 'that' for people or things in defining clauses.",
        "examples": ["The woman who lives next door is a doctor.", "I bought a phone which has a great camera."],
        "grammar": [
            {
                "prompt": "The man ___ car was stolen has filed a police complaint.",
                "options": ["who", "whose", "which", "that"],
                "answer": "B",
                "explanation": "We use 'whose' to show that the car belongs to the man: 'the man whose car…'",
            },
            {
                "prompt": "This is the café ___ we met last week.",
                "options": ["where", "which", "who", "whose"],
                "answer": "A",
                "explanation": "The café is a place, so we use 'where' to refer to it.",
            },
        ],
        "vocab": [
            {"word": "reliable", "meaning": "able to be trusted to work well or behave well", "example": "My new internet provider is fast and reliable."},
            {"word": "flexible", "meaning": "able to change easily to suit new conditions", "example": "A flexible job lets me manage my studies and work."},
            {"word": "beneficial", "meaning": "having a good or useful effect", "example": "Reading every day is beneficial for your vocabulary."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'reliable' correctly?",
            "options": [
                "We need a reliable internet connection for online classes.",
                "He is reliable to finish the work on time.",
                "The bus is reliable late every morning.",
                "She replied reliable to my email.",
            ],
            "answer": "A",
            "explanation": "'Reliable' describes something you can trust to work well: 'a reliable internet connection'.",
        },
        "sentence": {
            "prompt": "Write one sentence using a relative clause (who/which/that) and 'reliable'.",
            "target": "reliable",
            "hint": "Example: My colleague, who is very reliable, helped me finish the report.",
        },
        "speaking": {
            "prompt": "Describe a person who has influenced you, using relative clauses.",
            "tip": "Use 'who' for people: She is the person who…",
        },
    },
    {
        "topic": "Modals of deduction: must, might, can't",
        "concept": "Use 'must' when you are almost sure something is true, 'might/could' when it is possible, and 'can't' when you are sure something is impossible. Add 'be' before an adjective or noun.",
        "examples": ["The lights are on, so she must be at home.", "He can't be the manager — he joined last week."],
        "grammar": [
            {
                "prompt": "You've been travelling all day. You ___ be exhausted.",
                "options": ["must", "can't", "mustn't", "might not"],
                "answer": "A",
                "explanation": "You are almost sure about it, so use 'must be exhausted'.",
            },
            {
                "prompt": "He has just eaten two plates of rice. He ___ be hungry.",
                "options": ["must", "might", "can't", "should"],
                "answer": "C",
                "explanation": "It is impossible for him to be hungry after eating so much, so use 'can't be hungry'.",
            },
        ],
        "vocab": [
            {"word": "apparently", "meaning": "according to what you have heard, though you are not sure it is true", "example": "Apparently, the office will be closed on Friday."},
            {"word": "certainly", "meaning": "without any doubt", "example": "This is certainly the best meal I've had in weeks."},
            {"word": "exhausted", "meaning": "extremely tired", "example": "After the long journey, we were completely exhausted."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'exhausted' correctly?",
            "options": [
                "After the night shift, he was completely exhausted.",
                "She exhausted her homework and went to sleep.",
                "The food was exhausted at the party.",
                "I am exhausting after running five kilometres.",
            ],
            "answer": "A",
            "explanation": "'Exhausted' means extremely tired: 'After the night shift, he was completely exhausted.'",
        },
        "sentence": {
            "prompt": "Write one sentence using 'must' or 'can't' to make a guess about someone, and include 'exhausted'.",
            "target": "exhausted",
            "hint": "Example: She has been working since morning, so she must be exhausted.",
        },
        "speaking": {
            "prompt": "Your neighbour's car has not moved for a month. What do you think happened? Use must, might and can't.",
            "tip": "Make guesses: He must be on holiday. It can't be stolen. He might be working from home.",
        },
    },
    {
        "topic": "Gerunds and infinitives",
        "concept": "A gerund is verb + -ing used as a noun (reading, swimming). An infinitive is 'to + verb' (to read, to swim). Some verbs take a gerund (enjoy, avoid, suggest), some take an infinitive (decide, hope, plan), and a few take both with a change in meaning.",
        "examples": ["I enjoy listening to podcasts.", "She decided to join a spoken English class."],
        "grammar": [
            {
                "prompt": "I suggest ___ more English movies with subtitles.",
                "options": ["watch", "watching", "to watch", "watched"],
                "answer": "B",
                "explanation": "'Suggest' is followed by a gerund: 'suggest watching'.",
            },
            {
                "prompt": "He has decided ___ for higher studies next year.",
                "options": ["applying", "to apply", "apply", "applied"],
                "answer": "B",
                "explanation": "'Decide' is followed by an infinitive: 'decided to apply'.",
            },
        ],
        "vocab": [
            {"word": "avoid", "meaning": "to stay away from someone or something", "example": "Try to avoid using your native language during the speaking task."},
            {"word": "consider", "meaning": "to think carefully about something before deciding", "example": "Have you considered joining the evening batch?"},
            {"word": "keen", "meaning": "very interested and eager to do something", "example": "She is keen on improving her pronunciation."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'avoid' correctly?",
            "options": [
                "You should avoid eating too much sugar at night.",
                "He avoided to answer the question.",
                "We avoid for the traffic by leaving early.",
                "She avoids to meet her neighbours.",
            ],
            "answer": "A",
            "explanation": "'Avoid' is followed by a gerund: 'avoid eating', 'avoid making'.",
        },
        "sentence": {
            "prompt": "Write one sentence about learning English using 'avoid' + verb-ing.",
            "target": "avoid",
            "hint": "Example: I avoid translating every sentence into my first language.",
        },
        "speaking": {
            "prompt": "What do you enjoy doing in your free time, and what have you decided to learn this year?",
            "tip": "Use 'enjoy + verb-ing' and 'decide + to + verb'.",
        },
    },
    {
        "topic": "Past continuous vs past simple: interrupted actions",
        "concept": "Use the past continuous (was/were + verb-ing) for a longer background action in progress, and the past simple for a shorter action that interrupted it. Join them with 'when' or 'while'.",
        "examples": ["I was cooking dinner when the phone rang.", "While she was walking home, it started to rain."],
        "grammar": [
            {
                "prompt": "I ___ a shower when the doorbell rang.",
                "options": ["took", "was taking", "am taking", "have taken"],
                "answer": "B",
                "explanation": "The shower was in progress when the bell rang, so use the past continuous: 'was taking'.",
            },
            {
                "prompt": "While they ___ football, it started to rain heavily.",
                "options": ["played", "were playing", "play", "have played"],
                "answer": "B",
                "explanation": "'While' introduces a longer ongoing action: 'were playing'.",
            },
        ],
        "vocab": [
            {"word": "interrupt", "meaning": "to stop something from continuing for a short time", "example": "Sorry to interrupt, but can I ask a quick question?"},
            {"word": "realize", "meaning": "to become aware of something you did not notice before", "example": "I suddenly realized that I had left my phone at home."},
            {"word": "meanwhile", "meaning": "at the same time as something else is happening", "example": "I was cooking dinner. Meanwhile, my sister was setting the table."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'realize' correctly?",
            "options": [
                "I didn't realize how much time had passed.",
                "She realized me that the shop was closed.",
                "He realized about his mistake later.",
                "Do you realize of the risk?",
            ],
            "answer": "A",
            "explanation": "'Realize' means to become aware of something, and it is not followed by 'about': 'I didn't realize how much time had passed.'",
        },
        "sentence": {
            "prompt": "Write one sentence with 'while' or 'when' using 'interrupt' in the past.",
            "target": "interrupt",
            "hint": "Example: The power cut interrupted my class while I was presenting.",
        },
        "speaking": {
            "prompt": "Tell me about a time when something interrupted your plans.",
            "tip": "Use past continuous + past simple: I was planning to… when…",
        },
    },
]
