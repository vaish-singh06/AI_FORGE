# M2 question sets: ollama-qwen2.5:7b

Date: 2026-12-05

Ideas with questions: 0 of 15

## idea-01: Personal link shortener

> I want a small web app where I can paste a long URL and get a short link I can share. It should show how many times each link was clicked. Only I need to log in.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: one_liner: Input should be a valid string; assumptions.0: Input should be a valid string; assumptions.1: Input should be a valid string; assumptions.2: Input should be a valid string; assumptions.3: Input should be a valid string

## idea-02: Lab equipment booking

> Our college department has shared lab equipment like oscilloscopes and 3D printers. Students should be able to see what is free and book a time slot, and lab assistants should approve bookings. Everyone gets an email reminder before their slot.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: problem: Input should be a valid string; core_features.0.provenance: Extra inputs are not permitted; core_features.1.provenance: Extra inputs are not permitted; core_features.2.provenance: Extra inputs are not permitted

## idea-03: Hostel bill split

> An app for hostel students to split mess and shared bills, track who owes whom, and settle up by UPI.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: core_features.0.provenance: Extra inputs are not permitted; core_features.1.provenance: Extra inputs are not permitted

## idea-04: Something for farmers

> I want to build something that helps farmers. Maybe with AI.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: core_features.0.provenance: Extra inputs are not permitted; core_features.1.provenance: Extra inputs are not permitted

## idea-05: Second-hand textbook marketplace

> A marketplace where college students can list used textbooks, chat with buyers, and pay securely online. The platform takes a small commission and holds the money until the buyer confirms they got the book. Sellers need to verify their college email.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: core_features[1].name is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; The quote for core_features[2].name is not in the user's material: "Secure payment processing with commission fees". Copy a phrase word for word, or mark it assumed.; core_features[3].name is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove

## idea-06: Daily habit tracker

> A simple habit tracker where I add habits like "read 20 pages" and tick them off each day. It shows my streaks and a calendar heat map.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: problem: Input should be a valid string; target_users.0: Input should be a valid string; target_users.1: Input should be a valid string; success_metrics.0: Input should be a valid string; open_questions.0: Input should be a valid string

## idea-07: Recipe scaler

> Paste a recipe and say how many people you are cooking for, and it rescales all the ingredient amounts and converts units between metric and cups.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: size_reason: String should have at least 1 character

## idea-08: Club event RSVP page

> Our college club needs a page for each event where members can RSVP, see who else is coming, and the organiser can download the attendee list as a spreadsheet.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: target_users[0] is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; target_users[1] is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; core_features[0].name is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; target_users needs provenance that is stated (

## idea-09: Lost and found board

> A campus lost-and-found board where people post found items with a photo and the place they found them. Owners can claim an item by answering a question only the owner would know.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: problem is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; The quote for target_users[0] is not in the user's material: "Students". Copy a phrase word for word, or mark it assumed.; The quote for core_features[0].name is not in the user's material: "Post item detail and photo". Copy a phrase word for word, or mark it assumed.; size_reason is assumed. Assumed

## idea-10: Clinic appointment reminders

> A small clinic wants patients to book appointments online and get SMS or WhatsApp reminders the day before. Reception should see the day's schedule and mark no-shows.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: assumptions.0: Input should be a valid string; assumptions.1: Input should be a valid string; assumptions.2: Input should be a valid string; assumptions.3: Input should be a valid string; assumptions.4: Input should be a valid string

## idea-11: Internship application tracker

> Students track the internships they applied to, the stage of each application, and deadlines. The placement cell can see anonymised statistics for the whole batch.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: target_users[0] is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; target_users[1] is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; core_features[0].name is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; core_features[0].priority is assumed. Assumed

## idea-12: Event ticketing with QR check-in

> Organisers create events and sell tickets. Buyers get a QR code by email, and volunteers scan it at the gate with their phones, even if the internet is slow.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: problem: Input should be a valid string; target_users.0: Input should be a valid string; core_features.0.provenance: Extra inputs are not permitted; core_features.1.provenance: Extra inputs are not permitted; core_features.2.provenance: Extra inputs are not permitted

## idea-13: Multi-tenant helpdesk SaaS

> A helpdesk product that small companies sign up for. Each company gets its own workspace, support email address, ticket queue, agents with roles, and SLA timers. Billing is monthly per agent.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: core_features.0.provenance: Extra inputs are not permitted; core_features.1.provenance: Extra inputs are not permitted; core_features.2.provenance: Extra inputs are not permitted; core_features.3.provenance: Extra inputs are not permitted

## idea-14: Home-tutor marketplace

> Parents find verified home tutors by subject and area, book trial classes, and pay monthly. Tutors get paid out weekly after the platform fee. Both sides leave reviews.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: The quote for problem is not in the user's material: "Parents find verified home tutors by subject and area; tutors get paid out weekl". Copy a phrase word for word, or mark it assumed.; core_features[0].name is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; core_features[1].name is assumed. Assumed facts may appear only in assumptions or open_questions; mov

## idea-15: Fleet maintenance tracker

> A logistics company with 200 trucks wants to log services, get alerts before maintenance is due by distance or date, track parts inventory, and see cost per vehicle. Drivers report problems from a phone app.

**Failed:** AgentOutputError: intake: the model's answer still broke the rules after one repair: target_users[0] is assumed. Assumed facts may appear only in assumptions or open_questions; move it there or remove it.; target_users needs provenance that is stated (with a quote), answered or default.; core_features needs provenance that is stated (with a quote), answered or default.
