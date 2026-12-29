---
title: Kagoj Bujhi
emoji: 📄
colorFrom: indigo
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

# Kagoj Bujhi (কাগজ বুঝি)

Take a photo of an official paper. Hear in simple Bangla what it says, what you need to do, and by when.

Built with Sarvam AI for the Sarvam Year-End Hackathon.

**[Try it live](https://kagoj-bujhi-production.up.railway.app)** (it sleeps when idle, so refresh once if the first visit fails) · **[Watch the 2-minute demo](https://github.com/Dhruba531/kagoj-bujhi/blob/main/demo/checkpoint-2.mp4)**

## The problem

Bank notices, land papers, hospital bills and government letters in Bangladesh are written in formal Bangla or in English. Many people, especially older people, cannot tell what a paper wants from them. They pay someone to read it, wait for a relative, or miss a deadline.

## What it does

1. **Reads** a photo or PDF, in Bangla or English, printed or handwritten.
2. **Explains** it aloud in everyday Bangla.
3. **Shows it on the paper:** as the voice reads a sentence, the matching lines on the paper are highlighted. Tap anything to hear it and see the original words.
4. **Lists** what to do, the last date, the amount, and who to contact.
5. **Makes a short video** of the explanation with one tap. It shows the paper with the lines marked, large Bangla captions and the same voice. It can be saved, or sent to a relative.
6. **Answers questions** by voice, using only that paper.
7. **Warns** about scam wording, such as asking for a PIN, a fee before a prize or parcel, or keeping it secret from family. The video of such a paper is a warning too.
8. **Never explains medicine doses.** It shows those lines as written and says to ask a pharmacist or doctor.
9. **Never says an ordered test is done.** Tests on a prescription go on the to-do list, with their names as written.
10. **Never says what a lab result means.** It reads out the numbers and says to show the report to a doctor.

## How it uses Sarvam

| Step | Product | Model |
| --- | --- | --- |
| Photo or PDF to text, and where each line is on the page | Document AI Parse (Sarvam Vision) | `sarvam-vision-v1` |
| Text to action card, and answers | Sarvam 105B | `sarvam-105b` |
| Bangla under each quoted English line | Sarvam-Translate | `sarvam-translate:v1` |
| Spoken question to text | Saaras | `saaras:v4` |
| Spoken summary, answers and the voice in the video | Bulbul, or Sarvam's latest TTS model with early access | `bulbul:v3` unless `TTS_MODEL` is set |

The video needs no other model. The sentences come from Sarvam 105B and have already been checked, the voice is the one Bulbul has already made, and the browser draws the pictures.

## Why you can check it

A wrong date or amount can cost someone money, so the word of the model is not taken for it.

**The paper itself**

- The paper is split into numbered lines, and the model must cite line numbers. The app shows the real line, and that piece of the photo, never a quote written by the model.
- A short paper (up to 4 pages) is read twice in two ways. Numbers the two readings disagree on are marked "not sure".
- A claim that cites no real line is dropped.

**Numbers and dates**

- Every phone number, date (day, month and year) and other number, even a single digit or a word such as তিনটা, is compared with the cited line in code. If it does not match, it is marked "not sure" on screen and left out of the spoken summary and the video. If someone taps it or asks about it, the voice says it is not sure.
- A phone number with an impossible length is marked too. Sarvam Vision can lose or add a digit in a run such as 000, the same way in both readings.
- "With penalty" and "without penalty" are compared with what the paper says about the same date or amount. A clear swap is put right; anything else is marked.
- A price that rises with time (1,980, then 2,060, then 2,240) is one step on the to-do list, not three payments.
- A fine is not a price. "After the due date a fine of Tk 100" is added to the bill, but "Tk 950 with the late fee" is all of it.
- Simple sums are done again in code: the rent plus the late fee, the total less the advance, or 2,500 a month for 12 months. If the sum of the model is the same, it is not marked. Any other number that is not on the paper is.
- A sentence about what happens "if you do not" is dropped when the paper gives no such consequence.

**Questions about a day or an hour**

- "Can I pay on the 28th?", "is the counter open at 5 pm?", "will there be power on Monday evening?" Sarvam 105B reads the dates and hours right, but its yes or no was often a guess. So it first writes one line for itself that compares the question with the paper. That line is never shown. If the answer says the opposite of it, the app asks again. If the two still disagree, the answer is marked "not sure", unless the paper itself plainly says no.
- The last day, opening hours, days off, power cuts and appointments are then compared with the question in code (`app/hours.py`). If the answer does not fit, the app says what the paper says.
- What a paper leaves to the reader is worked out in code too: the weekday of a date, the end of "the next 24 hours", and the hour that "15 minutes early" means.
- If the last day is the 7th but the counter is closed on the day in the question, the app says both. If the paper gives only a last day, the app says that the paper does not mention whether the office is open on a Friday.
- Someone who asks about paying after the last date also hears the later price or the fine, and that the line is to be cut if the paper says so.
- A penalty step that does not apply on that day is left out before the model sees the paper. A postponed or cancelled date is marked as such.
- "By the 7th of every month" is read as the 7th of the month in the question, so rent, school fees and savings are compared like any other last day.
- A "yes" for a day outside the dates in the cited line is asked again. If it stays, the app gives the dates of the paper instead.
- If the counter is closed but the paper says that the app or the website works at any time, the app says that too.
- Before the app says "that is not in the paper", it asks the model a second time.

**Health and scams**

- A line of tests a doctor ordered reaches the model with "NOT done yet" written in it. If it still says a test was done, that sentence is replaced.
- Medicine lines, and the claims of a letter that it is genuine, are removed before the language model sees the paper. Questions about doses, or whether a paper is real, get a fixed answer.
- Plain rules in `app/safety.py` also catch scam wording the model misses: requests for a PIN or OTP, secrecy, staying on a call, money to the mobile number or bank account of a person, a fee before a parcel or job, installing an app or sharing the screen, reading out a code, and text written to fool the app. The merchant number of a school or shop is not flagged.
- For a likely scam, the voice reads only the warning, not the demands or promises of the letter. A question about a suspicious line gets the warning too, not an answer.

The checks compare the explanation with the text Sarvam Vision read. If Vision itself misreads a digit, they usually cannot tell. That is why the paper stays on screen, with private numbers covered.

## How well it works so far

The test papers are made up, except the six real pages named below. Most of them were also used to find and fix mistakes, so expect lower results on new papers.

Checks on Dec 25 and 26, 2026, through the real APIs:

| What was checked | Result |
| --- | --- |
| The explanation of 27 papers, 32 runs in all | 30 right, 2 with a wrong label on a date, both now fixed |
| The explanation of 12 more papers that had not been used before, at the first try | 8 right. 1 made up a consequence, 1 left out the amount, 1 marked its main sentence "not sure", 1 added where to pay. The first three are fixed |
| 54 hard questions about 16 papers, asked twice, some in dialect or in Latin letters | 108 of 108 right |
| 24 questions about days and hours, asked twice, on 6 papers that had not been used before | 39 of 48 fully right |
| 19 questions about paying late, asked twice, on 5 papers that had not been used before | 27 of 38 fully right |
| 48 everyday questions, asked twice, on 12 more papers that had not been used before | 74 of 96 fully right |
| 12 questions that the victim of a scam might ask | 11 got the warning, 1 got "no date in the paper" |
| Time from photo to explanation, 2 sample papers | under 4 seconds |
| Videos of a PDF, a bill and a scam letter | the voice starts within 0.05 seconds of its sentence; making one took 3 to 21 seconds |

The fourth, fifth and sixth rows are the fairest numbers for a question about a new paper: 140 of 182 answers, about 3 in 4, were fully right at the first try. The other 42:

| | Dec 25 (86 answers) | Dec 26 (96 answers) |
| --- | --- | --- |
| Right, but marked "not sure" | 6 | 11 |
| Right, but clumsy or not complete | 2 | 5 |
| Wrong or misleading | 12 | 6 |

The questions of the two days are not the same, so this only suggests that mistakes have become fewer. On Dec 25, 6 of the 12 mistakes were a "no" to paying late, although the paper allows it with a fine. On Dec 26 the app said "yes" once to applying one day after the last day, four times it left out that one can pay online or with an app when the office is closed, and once an answer began with "yes" instead of "no". The mistakes with a clear cause were fixed in code and are now tests.

Three earlier sets of 24 questions about days and hours gave 36, 34 and 31 of 48. That was before the model compared the question with the paper first. The sets are small and the papers differ, so this only suggests that the comparison helps.

**Mistakes that were found and fixed**

- The app read "by the 7th" as "not before the 7th" on 4 of 11 papers.
- It repeated the promises of a scam letter in its own voice.
- It gave medicine doses, and said that ordered tests were done.
- It swapped the prices with and without penalty.
- It gave the fine as the whole price after the last date.
- It answered "yes" to a postponed exam, and read a diagnosis out of a lab report.
- It made up what happens if an operation is not done, and left the instalment out of the explanation of a loan.
- It explained a filled-in PDF form as an empty one, because Sarvam Vision does not see what was typed into the boxes. The form is now turned into plain pages first.
- It read a very long PDF and then refused to explain it.

The cases are in `tests/`: 864 offline tests, which need no key. In repeated runs on the worst papers, 3 scam letters were flagged 27 times out of 27, prescriptions gave no dose 10 times out of 10, and a school notice with a merchant number was left alone 7 times out of 7.

**What is still weak**

- Not tested yet: real bills, prescriptions and scam letters, and real people asking about their own papers.
- Six real pages were read: a crumpled exam paper photographed by hand, a phone scan, a government notice, two pages of school notes and a page of mixed Bangla and English handwriting. The printed pages were mostly right, but one Bangla word in the notice was misread (ডিডিও as ভিডিও) with no warning. The Bangla handwriting was read badly, also with no warning.
- Some right sentences are still marked "not sure", mostly when the model cites the line next to the one it read. A sum that is not printed on the paper is marked too, unless it is one of the simple ones that are done again in code.
- A PDF with more than 1,500 lines or 60,000 letters is explained only up to that point. The app says from which page something is left out.
- Some papers count back from an event, such as "up to 12 hours before departure". The model often counts this wrong, so these answers are marked "not sure".
- The video has been tried only in Chrome on a Mac, not on a phone.
- 31 recordings of real people were sent through the microphone step ([source](https://huggingface.co/datasets/meetkai/bengali-asr-eval): Simple Voice Questions, CC BY 4.0, and Ben-10, CC0). They are general questions and talk, not questions about papers.

| Speech | Clips | Words heard wrong |
| --- | --- | --- |
| Standard Bangla, quiet room | 6 | 4% |
| Standard Bangla, with TV, traffic or other people talking | 15 | 22% |
| Dialects of 10 districts, free talk | 10 | 57% |

In the 21 standard Bangla clips, 17 questions kept their meaning. Chittagong, Sandwip, Kishoreganj and Rangpur speech was mostly not understood. The question is shown on screen as it was heard, but someone who cannot read will not notice a mistake there.

## Privacy

- The app has no database and saves no papers. The text stays in the browser tab.
- Account, card, NID and passport numbers, and a PIN, OTP or password printed on the paper, are masked right after reading, before the text goes to the language model or the screen. This goes by the words next to the number, so an unusual layout can still get through.
- The video is made in the browser of the reader and is not uploaded. It shows the paper with those numbers covered, but names and addresses can be read, so it should be sent only to people the reader knows.
- The page loads its Bangla fonts from Google Fonts, so Google sees the IP address of the visitor, but nothing about the paper.
- The photo itself is sent to Sarvam. The Sarvam docs give a retention time of [45 days](https://docs.sarvam.ai/doc-ai/resources/data-retention) on one page and [8 days](https://docs.sarvam.ai/doc-ai/api/document-intelligence/languages-formats-limits) on another. The home screen tells users this.
- Results for the built-in samples are kept in memory, so many visitors can try them for the price of one. The server checks that a text really comes from a sample before keeping it. No paper or typed question of a visitor is kept.

It explains papers. It does not give legal, medical or financial advice.

## What a paper costs

At the Sarvam prices on Dec 24, 2026, one credit is one rupee. These are estimates from the price list.

| Paper | Credits |
| --- | --- |
| One page, with the full voice summary | about 3 |
| The video of that page | nothing more, because it uses the same sound |
| 20-page PDF (read once, not twice) | about 12 |
| Each English line opened for its Bangla translation | about 0.2 |

`DAILY_CALL_CAP` (600 by default) stops the app for the day after very roughly 200 to 300 credits. One visitor can use a third of it, and make 90 requests a minute. People who share one internet address, as on some mobile networks, share those limits.

## Run it

You need [uv](https://docs.astral.sh/uv/) and a [Sarvam API key](https://indus.sarvam.ai/key-management).

```bash
cp .env.example .env        # then put your key in .env
uv run --env-file .env uvicorn app.main:app --port 8000
```

Open http://localhost:8000. Phones allow the microphone and the video only over HTTPS, so test those on a phone with the hosted version. The video needs a recent Chrome or Edge, or Safari 26 or newer. Where it cannot be made, the button is hidden.

```bash
uv run pytest                                               # offline tests, no key needed
uv run --with playwright python -m scripts.check_page       # the page and the video in Chrome, with fake replies, no key needed
uv run --env-file .env python -m scripts.try_live --voice   # 6 sample papers through the real APIs, about 2 credits each
uv run python -m tests.fake_sarvam                          # the page with fake replies, on port 8001
```

To host it, use any service that builds a Dockerfile, and add `SARVAM_API_KEY` as a secret variable there. The app listens on `PORT`, or on 7860 if that is not set. Set `DAILY_CALL_CAP` to change the daily limit. Run only one copy: the limits are counted in memory, so they also start again when the server restarts or wakes from sleep. Hugging Face needs a paid plan for a Docker Space.

To use Sarvam's latest TTS model, set `TTS_MODEL` and `TTS_SPEAKER` to the names Sarvam gave you. Long text is sent in parts, and English short forms such as CBC are spelled in Bangla first. If that model fails or your access ends, `bulbul:v3` speaks instead.

Visitors are told apart by the last public address in `X-Forwarded-For`, because a visitor can make up the earlier ones. On Railway the app uses `X-Real-IP` instead. Neither has been tried on a real host yet. After hosting, open the app from two networks and check that one can still use it after the other has reached its limit.

## Sample papers

The papers in `app/static/samples` are made up, including every name, number and organisation.
