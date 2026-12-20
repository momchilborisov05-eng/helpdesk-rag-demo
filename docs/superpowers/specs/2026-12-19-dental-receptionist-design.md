# Dental front desk demo: design

Replaces the e-bike theme of `2026-12-17-helpdesk-rag-demo-design.md`. Everything in that document about retrieval,
checks, limits, privacy and the 45-question test still holds. Only the subject, the content, the page and the widget's
wording change.

**Why.** Upwork clients ask for an "AI receptionist" more often than for a support chatbot (about 161 open jobs for that
phrase on 2026-12-19, plus about 275 for voice agents). A dental practice is the most common small-business example and
every visitor understands it at once. The demo shows the part a receptionist chat can do honestly: answer from the
practice's own pages, say when it does not know, and pass the question or an appointment request to a person.

**Not in scope.** Diagnosis, symptoms, medicines, home care, a real calendar or real bookings, voice, other languages
than English, any contact detail, any real person's name.

## The practice

Ollander Dental Studio, an invented dental studio in an unnamed US city. Name checked on 2026-12-19: no practice called
Ollander found (nearest: Kollander, Kolander, Ollen, Ollyton Dental Clinic). Similar names were dropped: Pellow (close to
Fellows Family Dental) and Quillon (a town in Chile with a dental clinic, and a real dentist's surname).

Every page carries a fixed bar: "Demo practice. Ollander Dental Studio is invented. Nobody here can treat you."
No phone number, email, street number or staff name appears anywhere. Pages say "call the studio" instead.

US English, prices in dollars, times as "8 am". No "a.m.", "Dr." or "e.g.": the sentence splitter would cut a sentence
after them.

## Facts (the articles are the source; this list keeps them consistent)

- Hours: Monday, Wednesday, Thursday 8 am to 5 pm; Tuesday 10 am to 7 pm; Friday 8 am to 1 pm; closed on weekends and
  public holidays. The phone is answered in the same hours.
- Where: second floor of the Wren Street building, above the pharmacy. Elevator, step-free entrance from the parking lot.
  6 free patient spaces behind the building, a paid public lot across the street, a bike rack, bus stop "Wren Street".
- Prices: new patient exam with X-rays $145 (60 minutes); check-up $85 (30 minutes); hygienist cleaning $120
  (45 minutes); check-up and cleaning together $190 (75 minutes); emergency exam $95, treatment extra; child check-up $45,
  free first visit under 4; white fillings $160 to $280; crown $1,150 with the temporary crown; in-studio whitening $450
  (90 minutes); take-home whitening trays $290; laughing gas $60 a visit; late cancellation or missed visit $50; printed
  records $10, digital copies free.
- Booking: "Request an appointment" on the page, a call, or the front desk; requests answered within 1 working day.
  Short-notice list by text.
- Cancel or move at least 48 hours ahead for free. Later, or not coming: $50. A second missed visit within 12 months:
  a $50 deposit to book the next one, counted toward that visit. More than 15 minutes late: the visit may be shortened or
  moved.
- Reminders by text and email 3 days before and on the morning of the visit. Reply YES to confirm.
- First visit: forms online or arrive 15 minutes early; bring photo ID, insurance card, a list of medicines, X-rays from
  the last 2 years; under 18 with a parent or guardian.
- Paying: on the day, by card, phone or cash; no checks; HSA and FSA cards work. Plans over $600: up to 6 monthly
  payments, no interest, the first on the day of treatment.
- Insurance: out of network with every insurer; itemized receipt the same day, or the studio files the claim for free.
  Not a Medicaid provider. Pre-treatment estimate for treatment over $500; insurers reply in 2 to 4 weeks. Written
  estimates hold for 90 days. Overpayments refunded to the same card within 10 working days.
- Treatments done here: check-ups, cleaning, white fillings, crowns, bridges, whitening, root canal treatment on front
  teeth and premolars. Referred: implants, braces and clear aligners, wisdom teeth, root canals on molars, gum surgery;
  referral letter within 2 working days.
- Whitening: 18 or older, a check-up in the last 6 months, $100 deposit for in-studio whitening, refunded if cancelled at
  least 48 hours ahead.
- Crowns: two visits about 2 weeks apart; a lost temporary crown is refitted the same or next working day for free.
- Nervous patients: 15 extra minutes on the first visit at no charge, an agreed stop signal, own headphones, laughing gas.
  No sedation pills or IV sedation.
- Children: from the first tooth or age 1; teenagers of 16 or 17 may come alone with a signed consent form.
- Emergencies: same-day slots every weekday morning; after hours the recording gives the on-call dentist's number for
  patients of the studio. Call 911 for swelling that makes breathing or swallowing hard, bleeding that does not stop, or a
  face or jaw injury from an accident.
- Access and language: one wheelchair-size treatment room, a hearing loop at the front desk, assistance dogs welcome,
  large-print forms. English and Spanish at the front desk; interpreters for other languages and sign language free with
  3 working days' notice.
- Records: digital copies free within 10 working days; transfer with a signed release form; nothing shared without
  written consent. Complaints go to the practice manager, reply within 5 working days.

## 24 pages, 4 groups

| Booking and visits | Prices and payment | Treatments | At the studio |
|---|---|---|---|
| book-an-appointment | prices | check-ups-and-cleaning | opening-hours |
| cancel-or-move-a-visit | ways-to-pay | fillings | getting-here-and-parking |
| missed-and-late-appointments | payment-plans | teeth-whitening | accessibility |
| your-first-visit | dental-insurance | crowns-and-bridges | children |
| what-to-bring | estimates-and-treatment-plans | what-we-refer | dental-emergencies |
| reminders-and-confirmations | receipts-deposits-and-refunds | nervous-patients | your-records-and-privacy |

The pages describe logistics only. Where a page touches health, it sends the reader to the dentist or to 911.

## Model instructions (changes)

The assistant answers patient questions for the studio from the attached pages. On top of the existing rules: it does not
judge symptoms, diagnose, or suggest medicines or home care; it cannot see or change the calendar, records or bills; for
those it says what the pages say about booking or emergencies, or writes the "couldn't find this" sentence.

## Page

Story: the visitor lands on a plan of the studio, follows a patient's route through it, asks the front desk at each stop,
then tries to catch the chat out and reads how an answer is checked.

- Look: a clinic's wayfinding signs. Cool white paper (#f2f5f4), navy ink (#16324a), grey-blue text (#4d6273), hairlines
  (#b9c6cc), one accent: a deep rose (#c73562, 5:1 on white) for buttons, the active room and the marked source sentence
  (as a pale tint). Sofia Sans Extra Condensed for headings and signs, Golos Text for text; both are already in the
  project. My call: DESIGN.md suggests Literata for dentists, but a new font file would be a download, and condensed
  signage fits the floor plan.
- Hero: a line drawing of the floor plan (entrance and elevator, front desk, waiting room, hygiene room, treatment room,
  X-ray) with a dashed patient route and 6 numbered stops. The route is a real sequence, so the numbers are earned. Each
  stop is a button that asks the chat a question about that point of the visit; pointing at a stop lights its room.
  The one animation: the route draws itself once on load, and not at all with reduced motion.
- Two buttons: "Open the chat" and "Request an appointment".
- Then, as before: "Try to catch it out" (answered, not covered, tricks), "From question to answer", the 24 pages, and
  the footer about privacy and limits.

## Widget

Header "Front desk", subtitle "Demo practice. AI answers from 24 patient pages." Refusals hand the question to the front
desk with the same email ticket as before. New: an appointment request form (reason, preferred days, time of day, email)
that shows "The request the front desk would get" with a "Not sent" stamp. Nothing is sent or stored; the email stays in
the page. The form opens from the page button, from the greeting, and under any answer that cites `book-an-appointment`.

## Test

As before: 12 development questions for tuning, 45 questions written before the first live run (32 answerable,
10 not covered, 3 manipulation), every page covered by at least one question, no overlap with the page's own example
questions. The search lexicon is rewritten from the pages' own vocabulary before the 45 questions are written.

## Details added while writing the pages

The pages needed a few rules the list above does not have. They are as invented as the rest:

- Illness: the $50 fee is waived once every 12 months if the patient called before the visit.
- A visit moved because the patient was late is not charged the $50 fee; the patient pays only for what was done.
- When the dentist runs more than 20 minutes behind, the front desk says so on arrival; the patient may wait or move
  the visit at no cost.
- Tuesday's last appointments start at 6 pm.
- Payment plans: no credit check; a failed payment is retried after 5 days, a second failure makes the rest due.
  Check-ups, cleanings, emergency exams and whitening cannot go on a plan.
- An itemized receipt is emailed on the day of every visit; receipts of the last 2 years on request. Cash payments are refunded in cash at the front desk.
- The $50 deposit after missed visits is kept if that visit is missed too.
- Crown: first visit about 90 minutes, second about 45 minutes. Small X-rays at a check-up once a year, included.
- Fillings take 30 to 60 minutes; no silver (amalgam) fillings; sound fillings are not replaced for their looks.
- Take-home trays are collected about 1 week after the scan.
- Parking: 2 of the 6 patient spaces are wide spaces for wheelchair users. The street door has two steps, the back
  door none; both lead to the elevator.
- Children: a first visit is short; teeth are counted and brushing is shown. Fillings for children are done here.
- Nervous patients: first appointment of the day on request; a friend may come into the room.
- The specialist sets their own prices; a referral costs nothing; the specialist sends the studio a report.
- Reminders: text reminders can be switched off at the front desk; email reminders always go out.
