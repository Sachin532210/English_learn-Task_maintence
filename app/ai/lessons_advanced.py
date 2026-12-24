"""Advanced (C1) lessons: 10 days of grammar, vocabulary, sentences and speaking."""

from __future__ import annotations

LESSONS: list[dict] = [
    {
        "topic": "Third conditional: unreal past",
        "concept": "Use the third conditional to imagine a different past that cannot be changed now: If + past perfect, would have + past participle.",
        "examples": ["If I had studied harder, I would have passed the exam.", "If she hadn't missed the bus, she would have arrived on time."],
        "grammar": [
            {
                "prompt": "If we ___ earlier, we would have got better seats.",
                "options": ["booked", "had booked", "would book", "have booked"],
                "answer": "B",
                "explanation": "The third conditional uses the past perfect after 'if': 'If we had booked earlier…'",
            },
            {
                "prompt": "He ___ the contract if he had read it carefully.",
                "options": ["wouldn't sign", "wouldn't have signed", "didn't sign", "hadn't signed"],
                "answer": "B",
                "explanation": "The result clause takes 'would have + past participle': 'wouldn't have signed'.",
            },
        ],
        "vocab": [
            {"word": "hindsight", "meaning": "the ability to understand an event only after it has happened", "example": "In hindsight, I should have taken the earlier train."},
            {"word": "regret", "meaning": "to feel sad or sorry about something you did or did not do", "example": "She regrets not applying for the scholarship."},
            {"word": "unfortunately", "meaning": "used to say that something is sad or disappointing", "example": "Unfortunately, we missed the last metro."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'regret' correctly?",
            "options": [
                "I regret not taking that opportunity.",
                "I regret to not take that opportunity.",
                "She regrets for leaving the job.",
                "He regretted about his decision.",
            ],
            "answer": "A",
            "explanation": "'Regret' is followed by a gerund (regret not taking) or a noun (regret his decision), not by 'about'.",
        },
        "sentence": {
            "prompt": "Write one sentence with the third conditional using 'regret' or 'in hindsight'.",
            "target": "regret",
            "hint": "Example: In hindsight, I regret not buying that flat when it was cheaper.",
        },
        "speaking": {
            "prompt": "Describe a decision you would have made differently in the past. Why?",
            "tip": "Third conditional: If I had known…, I would have…",
        },
    },
    {
        "topic": "Inversion for emphasis",
        "concept": "In formal English we can start a sentence with a negative or limiting adverbial and then invert the subject and auxiliary: 'Never have I seen such a crowd.' 'Not only did she pass, but she also topped the class.'",
        "examples": ["Rarely do we get such an opportunity.", "Not only was he late, but he also forgot the documents."],
        "grammar": [
            {
                "prompt": "Never ___ such a beautiful sunset before that evening.",
                "options": ["I saw", "have I seen", "I have seen", "did I saw"],
                "answer": "B",
                "explanation": "After the negative adverbial 'Never' at the start, invert the auxiliary and subject: 'have I seen'.",
            },
            {
                "prompt": "Not only ___ the exam, but she also won a scholarship.",
                "options": ["she passed", "did she pass", "she did pass", "passed she"],
                "answer": "B",
                "explanation": "With 'Not only' at the beginning, use question word order: 'did she pass'.",
            },
        ],
        "vocab": [
            {"word": "compelling", "meaning": "so interesting or convincing that it makes you pay attention", "example": "She gave a compelling argument for working from home."},
            {"word": "prevalent", "meaning": "common or widespread in a particular area or at a particular time", "example": "Remote work is increasingly prevalent in the IT industry."},
            {"word": "undeniably", "meaning": "in a way that is certainly true and cannot be argued with", "example": "The plan is undeniably ambitious, but it is achievable."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'compelling' correctly?",
            "options": [
                "The documentary tells a compelling story about rural India.",
                "He compelling me to join the meeting.",
                "The food was compelling and very tasty.",
                "She spoke compelling about her experience.",
            ],
            "answer": "A",
            "explanation": "'Compelling' means so interesting or convincing that it holds your attention: 'a compelling story', 'a compelling argument'.",
        },
        "sentence": {
            "prompt": "Write one sentence beginning with 'Not only' or 'Rarely', using 'compelling'.",
            "target": "compelling",
            "hint": "Example: Rarely have I heard such a compelling explanation of the problem.",
        },
        "speaking": {
            "prompt": "Describe a talk, book or film that you found compelling. Why did it hold your attention?",
            "tip": "Try one inversion for effect: Not only did the story…, but it also…",
        },
    },
    {
        "topic": "Subjunctive and formal 'that' structures",
        "concept": "After verbs like suggest, recommend, insist and demand, and after expressions like 'It is essential that', formal English uses the base form of the verb for all subjects: 'I suggest that he take the earlier flight.'",
        "examples": ["The doctor recommended that she rest for a week.", "It is essential that every employee attend the training."],
        "grammar": [
            {
                "prompt": "The manager insisted that the report ___ by Monday.",
                "options": ["is submitted", "be submitted", "was submitted", "submits"],
                "answer": "B",
                "explanation": "After 'insist that' in formal English, use the base form: 'be submitted'.",
            },
            {
                "prompt": "It is important that she ___ informed about the change.",
                "options": ["is", "be", "was", "will be"],
                "answer": "B",
                "explanation": "The structure 'It is important that + subject + base verb' takes 'be': 'she be informed'.",
            },
        ],
        "vocab": [
            {"word": "stipulate", "meaning": "to state clearly what must be done as part of an agreement", "example": "The contract stipulates that payment must be made within 30 days."},
            {"word": "comply", "meaning": "to act according to a rule, order or request", "example": "All employees must comply with the new safety rules."},
            {"word": "discrepancy", "meaning": "a difference between two things that should be the same", "example": "The auditor found a discrepancy between the two invoices."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'comply' correctly?",
            "options": [
                "All branches must comply with the new guidelines.",
                "We must comply to the rules.",
                "She complied the request immediately.",
                "The company is comply with the law.",
            ],
            "answer": "A",
            "explanation": "'Comply' is followed by 'with': 'comply with the rules / guidelines / law'.",
        },
        "sentence": {
            "prompt": "Write one formal sentence using 'It is essential that…' and 'comply'.",
            "target": "comply",
            "hint": "Example: It is essential that every vendor comply with our data policy.",
        },
        "speaking": {
            "prompt": "What rules should every employee follow in a good workplace? Give two or three suggestions using formal structures.",
            "tip": "Use 'It is essential that…' or 'I recommend that…' + base verb.",
        },
    },
    {
        "topic": "Participle clauses",
        "concept": "Participle clauses are short phrases using -ing (active) or a past participle (passive) that replace longer clauses. They make writing more concise: 'Having finished the report, she emailed it.' 'Built in 1890, the building is now a museum.'",
        "examples": ["Feeling tired, I decided to take a short break.", "Written in simple language, the guide is easy to follow."],
        "grammar": [
            {
                "prompt": "___ the report, she emailed it to the client.",
                "options": ["Finish", "Having finished", "Finished", "To finishing"],
                "answer": "B",
                "explanation": "The action of finishing happened before emailing, so the perfect participle 'Having finished' is correct.",
            },
            {
                "prompt": "___ in 1890, the building is now a museum.",
                "options": ["Building", "Built", "Having built", "To build"],
                "answer": "B",
                "explanation": "The building receives the action (it was built), so use the past participle: 'Built in 1890…'",
            },
        ],
        "vocab": [
            {"word": "streamlined", "meaning": "made simpler and more efficient by removing unnecessary parts", "example": "The new approval process is much more streamlined."},
            {"word": "feasible", "meaning": "possible to do easily or successfully", "example": "Working from home is feasible for most of our team."},
            {"word": "oversee", "meaning": "to watch over and manage a process or group of people", "example": "She was hired to oversee the launch of the new product."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'feasible' correctly?",
            "options": [
                "The committee will decide whether the plan is feasible.",
                "He was feasible with the new schedule.",
                "We need a feasible of time to complete the work.",
                "It is not feasible of us to travel next week.",
            ],
            "answer": "A",
            "explanation": "'Feasible' means possible to do: 'whether the plan is feasible'. It is often followed by 'for': 'feasible for our team'.",
        },
        "sentence": {
            "prompt": "Write one sentence using a participle clause and 'feasible'.",
            "target": "feasible",
            "hint": "Example: Given the tight deadline, it is not feasible to add more features.",
        },
        "speaking": {
            "prompt": "Describe a recent decision you made after thinking carefully. Start one sentence with a participle clause.",
            "tip": "Example: Having compared both offers, I decided to choose the second one.",
        },
    },
    {
        "topic": "Cleft sentences: It was… that / What… is",
        "concept": "Cleft sentences split one idea into two clauses to emphasise a particular part: 'It was Ravi who broke the window.' 'What I need is a quiet place to study.'",
        "examples": ["It was the delay in payment that caused the problem.", "What surprised me most was her calm reply."],
        "grammar": [
            {
                "prompt": "It was my manager ___ helped me get the transfer.",
                "options": ["which", "who", "whose", "what"],
                "answer": "B",
                "explanation": "For people, use 'who' in an 'It was… who' cleft sentence.",
            },
            {
                "prompt": "___ I need most right now is a good night's sleep.",
                "options": ["That", "What", "It", "Which"],
                "answer": "B",
                "explanation": "'What I need is…' is a common cleft structure that puts the focus on the thing you need.",
            },
        ],
        "vocab": [
            {"word": "emphasize", "meaning": "to give special importance or attention to something", "example": "The coach emphasized the importance of daily practice."},
            {"word": "ultimately", "meaning": "finally; in the end", "example": "Ultimately, consistency matters more than talent."},
            {"word": "priority", "meaning": "something that is more important than other things and should be dealt with first", "example": "My top priority this week is finishing the project report."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'priority' correctly?",
            "options": [
                "Finishing the report is my top priority today.",
                "I priority the meeting over lunch.",
                "She gave priority for her studies.",
                "This task is more priority than that one.",
            ],
            "answer": "A",
            "explanation": "'Priority' is a noun: 'my top priority', 'give priority to something', 'a high priority'.",
        },
        "sentence": {
            "prompt": "Write one sentence with 'What… is' or 'It was… that', using 'priority'.",
            "target": "priority",
            "hint": "Example: What matters most is making your health a priority.",
        },
        "speaking": {
            "prompt": "What is the one thing that helps you learn best? Answer using 'What… is…'.",
            "tip": "Example: What helps me most is listening to short English podcasts on my commute.",
        },
    },
    {
        "topic": "Wish and If only + past perfect",
        "concept": "Use 'wish' + past simple for regrets about the present ('I wish I had more time'), 'wish' + past perfect for regrets about the past ('I wish I had taken the job'), and 'wish' + would for annoyance or wanting change ('I wish he would reply faster').",
        "examples": ["I wish I had learned English sooner.", "If only I hadn't deleted that file!"],
        "grammar": [
            {
                "prompt": "I wish I ___ more attention in my English classes at school.",
                "options": ["paid", "had paid", "would pay", "pay"],
                "answer": "B",
                "explanation": "The regret is about the past (school days are over), so use the past perfect: 'had paid'.",
            },
            {
                "prompt": "If only I ___ my umbrella with me yesterday!",
                "options": ["bring", "brought", "had brought", "would bring"],
                "answer": "C",
                "explanation": "A regret about yesterday needs the past perfect: 'had brought'.",
            },
        ],
        "vocab": [
            {"word": "proactive", "meaning": "acting in advance to deal with a problem before it happens", "example": "Being proactive about your health can prevent serious problems."},
            {"word": "ideally", "meaning": "used to describe what would be perfect, even if it is not realistic", "example": "Ideally, we should submit the application by the end of this week."},
            {"word": "procrastinate", "meaning": "to delay doing something that needs to be done", "example": "I used to procrastinate, but now I start every assignment on the day it is given."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'procrastinate' correctly?",
            "options": [
                "If you procrastinate, small tasks can pile up quickly.",
                "He procrastinated the meeting until Friday.",
                "Stop to procrastinate and start working.",
                "I need to procrastinate my decision for a few days.",
            ],
            "answer": "A",
            "explanation": "'Procrastinate' means to keep delaying something you should do. It describes the habit, while 'postpone' takes an object: 'postpone the meeting'.",
        },
        "sentence": {
            "prompt": "Write one sentence with 'I wish' or 'If only' about your English learning, using 'procrastinate'.",
            "target": "procrastinate",
            "hint": "Example: I wish I hadn't procrastinated so much before my last exam.",
        },
        "speaking": {
            "prompt": "What is one thing you wish you had done differently in your career or studies? Why?",
            "tip": "Use: I wish I had + past participle.",
        },
    },
    {
        "topic": "Passive with modals and perfect infinitives",
        "concept": "Combine modals with the passive: modal + be + past participle ('should be sent'), or modal + have been + past participle for the past ('should have been sent'). The second form is used for criticism or unrealised obligations.",
        "examples": ["The forms should be submitted by Friday.", "The mistake could have been avoided with a simple check."],
        "grammar": [
            {
                "prompt": "The client's email ___ before the meeting ended.",
                "options": ["should reply", "should be replied to", "should have been replied to", "should have replied"],
                "answer": "C",
                "explanation": "The email was not replied to in the past, so we use 'should have been + past participle'.",
            },
            {
                "prompt": "All safety rules ___ at every construction site.",
                "options": ["must follow", "must be followed", "must have followed", "must have been followed"],
                "answer": "B",
                "explanation": "For a present obligation in the passive, use 'modal + be + past participle': 'must be followed'.",
            },
        ],
        "vocab": [
            {"word": "mitigate", "meaning": "to make something bad less serious or harmful", "example": "Regular backups mitigate the risk of losing important data."},
            {"word": "adhere", "meaning": "to follow a rule, agreement or belief closely", "example": "The supplier must adhere to the agreed quality standards."},
            {"word": "liable", "meaning": "legally responsible for something", "example": "The company is liable for any damage caused by its equipment."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'mitigate' correctly?",
            "options": [
                "The new safety rules help mitigate the risk of accidents.",
                "We need to mitigate for the traffic by leaving early.",
                "The company mitigated the meeting to Monday.",
                "He mitigated that the plan was risky.",
            ],
            "answer": "A",
            "explanation": "'Mitigate' means to make something bad less serious: 'mitigate the risk', 'mitigate the damage'.",
        },
        "sentence": {
            "prompt": "Write one sentence using the passive with a modal and 'mitigate'.",
            "target": "mitigate",
            "hint": "Example: The losses could have been mitigated by a simple backup plan.",
        },
        "speaking": {
            "prompt": "Describe a mistake that could have been avoided at your workplace or college.",
            "tip": "Use 'could have been + past participle': The issue could have been avoided if…",
        },
    },
    {
        "topic": "Hedging and diplomatic language",
        "concept": "Hedging softens a statement so it sounds less direct or more polite. Use verbs like seem, appear and tend, and phrases like 'it seems that', 'there may be', 'to some extent', and 'I would suggest'.",
        "examples": ["It seems that there has been a slight delay.", "I would suggest we revisit the timeline."],
        "grammar": [
            {
                "prompt": "Which sentence is the most diplomatic way to disagree?",
                "options": [
                    "You are completely wrong.",
                    "I'm afraid I see this a little differently.",
                    "That makes no sense at all.",
                    "Everyone knows your idea won't work.",
                ],
                "answer": "B",
                "explanation": "'I'm afraid I see this a little differently' disagrees politely without attacking the other person.",
            },
            {
                "prompt": "The report suggests that costs ___ rising slightly this quarter.",
                "options": ["may be", "must be", "are definitely", "will have been"],
                "answer": "A",
                "explanation": "'May be' hedges the claim, which is appropriate when the evidence is not absolute.",
            },
        ],
        "vocab": [
            {"word": "presumably", "meaning": "used to say what you think is probably true", "example": "Presumably, the meeting was cancelled because the manager was travelling."},
            {"word": "somewhat", "meaning": "to some degree; a little", "example": "The first draft was somewhat longer than we expected."},
            {"word": "tentative", "meaning": "not certain or fixed; done without confidence", "example": "We have reached a tentative agreement on the price."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'tentative' correctly?",
            "options": [
                "We have made tentative plans to meet next Thursday.",
                "She tentative agreed to the proposal.",
                "The price is tentative to change.",
                "He gave a tentative of the new schedule.",
            ],
            "answer": "A",
            "explanation": "'Tentative' means not final or certain: 'tentative plans', 'a tentative agreement'.",
        },
        "sentence": {
            "prompt": "Write one sentence softening a complaint using 'somewhat' or 'tentative'.",
            "target": "somewhat",
            "hint": "Example: I think the delivery schedule is somewhat unrealistic.",
        },
        "speaking": {
            "prompt": "How would you politely tell a colleague that their report needs more work? Say it in two or three sentences using hedges.",
            "tip": "Use: It seems that…, There may be…, I would suggest…",
        },
    },
    {
        "topic": "Advanced relative clauses",
        "concept": "In formal English, a preposition can come before 'which' or 'whom': 'the meeting at which we agreed…'. Non-defining relative clauses add extra information, are separated by commas, and never use 'that'.",
        "examples": ["The policy, which was introduced last year, has reduced costs.", "She is the colleague with whom I share the project."],
        "grammar": [
            {
                "prompt": "The committee, ___ met yesterday, approved the new budget.",
                "options": ["that", "which", "who", "whom"],
                "answer": "B",
                "explanation": "A non-defining clause about a thing uses 'which' (never 'that') and is set off by commas.",
            },
            {
                "prompt": "The person to ___ you should send the documents is the HR manager.",
                "options": ["who", "whom", "which", "whose"],
                "answer": "B",
                "explanation": "After a preposition, use 'whom' for a person: 'to whom you should send'.",
            },
        ],
        "vocab": [
            {"word": "unprecedented", "meaning": "never having happened or existed before", "example": "The company saw unprecedented growth in its first year."},
            {"word": "juxtapose", "meaning": "to place two things side by side to compare or contrast them", "example": "The exhibition juxtaposes traditional art with modern digital work."},
            {"word": "encompass", "meaning": "to include a wide range of things", "example": "The new course encompasses grammar, vocabulary, and speaking practice."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'unprecedented' correctly?",
            "options": [
                "The city experienced unprecedented rainfall this monsoon.",
                "The rain was unprecedented to fall for two hours.",
                "He was unprecedented about the meeting time.",
                "They unprecedented the record by ten minutes.",
            ],
            "answer": "A",
            "explanation": "'Unprecedented' means never having happened before: 'unprecedented rainfall', 'unprecedented growth'.",
        },
        "sentence": {
            "prompt": "Write one formal sentence with a non-defining relative clause (…, which…) using 'encompass'.",
            "target": "encompass",
            "hint": "Example: The workshop, which encompasses both theory and practice, runs for three days.",
        },
        "speaking": {
            "prompt": "Describe a place or event that left a strong impression on you. Use at least one non-defining relative clause.",
            "tip": "Example: The festival, which takes place every winter, attracts visitors from across the country.",
        },
    },
    {
        "topic": "Nominalisation and formal register",
        "concept": "Nominalisation turns verbs and adjectives into nouns. It makes writing more formal and compact: 'They decided to expand quickly' → 'Their decision to expand quickly'; 'They implemented the system' → 'The implementation of the system'.",
        "examples": ["The implementation of the new policy will begin next month.", "Her refusal to compromise surprised everyone."],
        "grammar": [
            {
                "prompt": "Which is the most formal version of 'They decided to delay the project'?",
                "options": [
                    "They decided to delay the project.",
                    "Their decision to delay the project was welcomed.",
                    "They made a decision that the project should be delayed.",
                    "They said they would delay the project.",
                ],
                "answer": "B",
                "explanation": "Option B uses the nominalisation 'their decision', which makes the sentence more formal and compact.",
            },
            {
                "prompt": "The ___ of the new software took three months.",
                "options": ["implement", "implementation", "implemented", "implementing"],
                "answer": "B",
                "explanation": "After 'the' we need a noun: 'implementation'.",
            },
        ],
        "vocab": [
            {"word": "subsequently", "meaning": "after something else happened; later", "example": "The proposal was approved and subsequently published on the website."},
            {"word": "implication", "meaning": "a possible effect or result of an action or decision", "example": "The new tax rules have serious implications for small businesses."},
            {"word": "substantiate", "meaning": "to provide evidence to prove that something is true", "example": "Please substantiate your claim with documents."},
        ],
        "vocab_quiz": {
            "prompt": "Which sentence uses 'implication' correctly?",
            "options": [
                "The decision has major implications for our budget.",
                "He implication that the report was wrong.",
                "We need to implication the new rules.",
                "She was implication in the project.",
            ],
            "answer": "A",
            "explanation": "'Implication' is a noun meaning a possible result or effect, usually followed by 'for': 'implications for our budget'.",
        },
        "sentence": {
            "prompt": "Write one formal sentence using a nominalisation and 'implication' (or 'subsequently').",
            "target": "implication",
            "hint": "Example: The delay in approval had serious implications for the launch.",
        },
        "speaking": {
            "prompt": "Summarise your main goal for the next year in two formal sentences, using at least one nominalisation.",
            "tip": "Example: My main priority is the improvement of my spoken English.",
        },
    },
]
