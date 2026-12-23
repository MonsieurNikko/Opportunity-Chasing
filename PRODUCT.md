# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack
delegated: static HTML/CSS/JS in `frontend/` served by `backend/serveur.py` (Python standard library), no framework and no build step, because the project is Python and must stay light.

## Users
A beginner retail investor in Europe who places orders by hand. They ask "what do I buy today?" and want to see the answer rather than read a report.

## Product Purpose
Hunt for early opportunities on individual companies and crypto, have specialised AIs argue about them, and give one piece of advice: buy, wait or avoid. Success is advice that can be scored later in a journal.

## Positioning
Four specialists (Quant, Veille, Prévision, Contrôle) disagree in the open, and the decision only becomes "buy" if none of the required votes is missing.

## Operating Context
A meeting starts from the local web page (`uv run -m backend.serveur`) or from Claude Code with `/conseil`. The page is watched live during the meeting, then replayed. On a PC and on a phone, both given the same care.

## Capabilities and Constraints
- Every market figure comes from `backend/outils/`, never from an AI.
- Advice only: no order, no broker credentials, no leverage.
- Prévision votes only when its model beat simple baselines; otherwise it is present without a vote.
- Verdicts: acheter, attendre, éviter. Two rounds of debate at most.
- After the verdict, the first things shown are the verdict, the company, the amount to stake and the amount that can be lost. The rest opens on click.
- Local page, no external request at run time. Phone access needs a network setting, undecided.

## Brand Commitments
- French, short words, very little text.
- User's own words: AIs gathered in a circle around a table, each working on its own thing, the decision-maker in the middle, animated, stylish, pleasant to look at.
- No look that reads as generic AI output.

## Evidence on Hand
Real scan, news and health data from the scripts. No real meeting has taken place yet: any demonstration must be labelled as such.

## Product Principles
1. Seen before read.
2. Disagreement stays visible.
3. The possible loss is as visible as the stake.
4. Animation shows real state, never fake activity.

## Accessibility & Inclusion
One focus at a time, no wall of text. Reduced-motion alternative required. Verdict never carried by colour alone.
