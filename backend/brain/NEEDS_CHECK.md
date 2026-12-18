# Needs-first live check

I picked these questions after development checks. The first scored pass used the real model and public feeds through FastAPI TestClient in the shared brain worktree. I reviewed the main answers against arithmetic, ordinary definitions and the returned source rows. This was a one-pass check, not a reliability estimate or a verification of every suggested reference.

19 of 20 main answers were correct. Four of those carried an unnecessary “closest available” warning. That leaves 15 of 20 without either issue. All twenty returned follow-ups. I kept the original miss in the score.

| Question | First answer, shortened | Review |
| --- | --- | --- |
| The climbing wall costs $17 each time or $56 to join plus $9 each time. When is joining strictly cheaper? | 8 visits | Correct |
| Four friends split a restaurant bill of $86 plus a 20% tip equally. How much each? | Asked for more information | Miss |
| I packed 108 orders and 9 were returned. What percentage came back? | 8.3333% | Correct |
| I sew 7 totes from 14 metres of fabric. At that rate how many metres do I need for 23 totes? | 46 m | Correct |
| At $32 a month versus $315 upfront for the year, how much can I save over the full year? | $69 | Correct |
| How many 24-seat coaches do I need to transport 173 people? | 8 | Correct |
| If a €95 backpack is reduced by 30%, what do I pay? | €66.50 | Correct |
| Why do wet clothes dry faster in a breeze? | Moving air replaces humid air | Correct |
| What does a seismograph record? | Ground motion | Correct |
| What's the distinction between an eclipse of the Sun and an eclipse of the Moon? | Moon between Earth and Sun versus Earth shadow on Moon | Correct |
| Why is yeast used in bread dough? | Fermentation produces carbon dioxide | Correct |
| What does the word archipelago mean? | A group of islands | Correct |
| What does a box plot show? | Median, quartiles, spread and outliers | Correct |
| What was the population of Namibia in 2022? | 2,889,662 | Correct answer with a misleading scope warning |
| Which had higher GDP per capita in 2023, Poland or Romania? | Poland, $22,145 vs $18,212 | Correct answer with a misleading scope warning |
| What percent of Malaysia's land was forest in 2022? | 58.03% | Correct answer with a misleading scope warning |
| Estimate the number of urban residents in Ecuador in 2022 from population times urban share. | 11,245,129 | Correct estimate using two World Bank observations |
| Using 2022 figures how many people in Morocco used the internet? Combine the adoption percentage with the population. | 33,558,829 | Correct estimate using two World Bank observations |
| What was the approximate national health spending of Denmark in 2022, multiplying spending per capita by population? | $38,081,638,859 | Correct estimate using two World Bank observations |
| Which country won the most gold medals at the 2016 Summer Olympics? | United States, 46 gold | Correct answer with a misleading scope warning |

The split failed because the number of diners was written as a word. After an input validation fix the same question returned $25.80 per person. I also narrowed when the app labels an answer as a proxy. Short reference names for direct knowledge are suggested reading, not independently fetched citations. External results depend on the source and on how the model interprets the question.
