You are helping me design the data model for my app. I am not a professional developer. Read AGENTS.md first.

My app: 
Presently ia a multi-tenant attendance tracker for charity schools and NGO type organisations. It records attendance at classes or other events. The app is designed to be flexible and allow for different types of organisation. Some will be charity schools that record student attendance, others will be NGOs that record meeting or event attendance. For this reason a class / teacher / student can also be referred to as event / organiser / attendee. When the platform owner creates an organisation, have fields that allow for storing class / teacher / student entity labels i.e. how an organisation refers to their entities. These labels will be displayed when in use by specific organisations. 

My paper sketch has these things in it: 
- Platform Owner: the owner of the platform that creates and manages organisations
- Organisation: the organisation whose attendance at classes (or events) is being recorded. 
- Admin: the administrator of an organisation.
- Teacher: the teacher teaching the class (or organiser hosting the event). 
- Student: student (or attendee) that attands the class (or event).
- Class: a one off or a weekly class (or event) for which attendance is recorded. 

Interview me about my data. Rules:
- Ask ONE question at a time and wait for my answer.
- Use plain English, no jargon. If you must use a database word, explain it in brackets.
- Ask about: what each thing is, which details are required, what must never be duplicated,
  which values are only allowed from a fixed list or within limits, how the things connect,
  and what should happen to connected records when something is deleted.
- Do NOT write any code, SQL or schema.
- Do NOT decide anything for me. If I am unsure, give me the options and what each means.
- Stop after about 10 questions.

When the interview is finished, draft docs/data-model.md using the template already in that
file. Fill in the tables, the relationships, the delete rule section (with MY reason in my
words) and a Mermaid erDiagram. Mark anything you guessed with "(GUESS: please check)".
Then list any decision you made that I did not specify.
