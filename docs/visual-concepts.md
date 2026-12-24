# Visual concepts

The over-the-board ideas that the three books (Fine, Giri's Italian, Sicilian) explain in words.
Collected by reading the text. The wording column is mostly paraphrase.

The notation below is built: `openview/annotations.py` reads and checks it, and
`ui/explain-board.js` acts it out on a board laid over the main one. How they are stored is
in `ovbook-format.md`. The concept tables further down are a guide for whoever
writes the annotations; nothing in the app reads them.

History, opinions and evaluations are left out on purpose.

## The rule

Each term is one animation that looks like nothing else on the board. A chess idea is not a term;
it is a combination of animations, played in order.

## Moves

Plain chess notation, with no keyword. The board plays the moves, then puts the position back.

| Written | Means |
|---|---|
| `Nxd4 Bxd4` | a normal sequence |
| `g4 -- h4 -- h5` | `--` skips a turn, so one side can carry out a plan |
| `Nxe4? Qa4+ Bd7 Qxe4` | `?` marks the tempting mistake with a small "?" badge; what follows punishes it |
| `g4 -- h4 -- h5 Ph5->pg6` | other terms can go between or after moves and are drawn as they are reached |

62 of the 128 ideas use moves. Illegal moves are rejected. A move must be by the side whose turn it
is, so an annotation about the other side's idea starts with `--`.

## The 13 animations

| Term | What happens on the board | Notation | Used by |
|---|---|---|---|
| **ray** | a beam shoots from the piece and a solid circle closes on the target; it can carry on through | `Bb2->` (all it sees), `Bb2->pd4`, `Ba1->pd4->` | 28 |
| **control** | a shield settles over a square or a piece of your own | `control Nc3 d5` | 24 |
| **freeze** | the piece or pawn ices over and can't move | `freeze pb7` | 7 |
| **bounce** | the piece sets off, hits a wall and springs back | `bounce pd6-d5` | 17 |
| **break** | a crack: a shield, ice, beam or pawn shelter falls apart | `break g7` | 10 |
| **weak** | the piece trembles, glowing red | `weak pd6` | 10 |
| **unguarded** | the pieces that could guard a square fade away, then a dotted red circle is left on it; the pieces can be real, or faint ones that are missing | `unguarded d5:p`, `unguarded h7:nf6`, `unguarded a2` | 7 |
| **outpost** | the piece settles in on a green square and a flag goes up beside it | `outpost Nd5` | 2 |
| **fill** | color floods an area | `fill queenside`, `kingside`, `center`, `dark`, `light`, or a piece: `fill Kg1` | 6 |
| **lane** | a file or diagonal lights up end to end, or a gate drops across it | `lane c open`, `lane 7 open`, `lane a8-h1 shut d5` | 6 |
| **threat** | the piece lunges at its target and pulls back; a red X marks the spot | `threat Qxf7`, `threat -- Qb3` | 3 |
| **count** | arrows run to the piece from each guard (green) and attacker (red) while the numbers tick up; on a wing, each pawn is ringed; `developed` rings the pieces that are out | `count d4`, `count queenside`, `count developed` | 4 |
| **jump** | the board slides over to another position | `jump alapin`, `jump alapin:12` | 6 |

If an idea can be made by combining these, it doesn't get a term. A new term needs a new animation.

Nothing plays until the reader clicks the phrase. Three words join animations:

| Word | Means |
|---|---|
| **then** | same idea, next step: what was shown fades back and it carries on by itself |
| **next** | a new idea: waits for the reader's next click, then carries on from the position as it stands |
| **or** | a new idea from the start: waits for a click, then puts the position back first |

A phrase with several ideas shows a dot for each. Clicking early finishes the current idea at once
and starts the next; after the last, a click closes the board.

After the colon in `unguarded`: `p` or `n` means every square such a piece would guard from (`P` or `N`
for White's); a piece and square names one guard, and several can be listed: `d5:pc6,nf6`.

`jump` goes to a section's opening position, to a number of half-moves along its main line
(`alapin:12`), to another book (`giri-italian/<section>`), to `start`, or to any FEN with `_` for its
spaces. It can come first, when a paragraph talks about a different position altogether.

## What is checked

An annotation that claims something untrue is left out, so a mistake never reaches the board.

- A piece must be on the square it is said to be on, and must really reach what it hits or guards.
- `control` is for empty squares and your own pieces; on an enemy piece it is a ray.
- `unguarded d5:p`: no such pawn may guard d5 now or by advancing. Bare `unguarded a2`: the piece on a2
  has no guard.
- `outpost`: a pawn supports the piece and no enemy pawn can chase it. A pawn already shown frozen or
  bounced doesn't count.
- `bounce`: the piece could make that move on an empty board. It stops at the first piece in its way.
- `lane c open`: at least one side has no pawn on the file. `shut d5`: something stands on d5.
- `count` includes pieces lined up behind others, such as a queen behind a pawn.

## Combinations

| Idea | Note | What the reader sees |
|---|---|---|
| Fixing a pawn (a6 and b7) | `a5 control Pa5 b6 freeze pb7` | the pawn arrives, b6 is shielded, b7 ices over |
| Pin | `Ba1->pd4-> freeze pd4` | the beam goes through the pawn, which ices over |
| Break prevented | `control Pe4 d5 control Nc3 d5 bounce pd6-d5` | two shields on d5, the pawn tries and springs back |
| Backward pawn | the same, then `weak pd6` | and the pawn it leaves behind trembles |
| Pawn chain | `control Pc3 d4 control Pd4 e5 weak Pc3` | each pawn shields the next; the base trembles red |
| Hole | `unguarded d5:p Nd5` | faint pawns fade from c6 and e6, d5 is circled, the knight moves in |
| Hole to outpost | `unguarded d5:p Nd5 control Pe4 d5 outpost Nd5` | the same, then the pawn shields the knight and the flag goes up |
| Missing defender | `control nf6 h7 unguarded h7:nf6 Bd3->ph7` | the knight guards h7, fades away, and the bishop hits h7 |

## Variations

The same animation can change a little to show a different kind of the same thing.

| Animation | Variation |
|---|---|
| ray | red when it hits an enemy piece, yellow when it only looks at a square, dashed once it passes through something |
| control | thicker with each extra guard |

## Several rays

- `then` separates steps: `Bb2-> then Bd3->`. Each ray comes in as the one before fades.
- Rays with no `then` between them leave almost together, for a fork or the bishop pair.
- Earlier steps stay faintly visible, so the last picture still shows them all.
- The book, engine and side-line arrows are on the main board, so they are covered while an
  explanation is showing.

## 1. How pieces relate

| Concept | How the books put it | Shown with |
|---|---|---|
| Attack | hits the pawn, eyes b7, challenges the knight | ray |
| Several attackers on one target | pressure on d4, piling up on the f-file | ray + count |
| Fork / double attack | hits the bishop and f2 at once | ray |
| Pin | pins the knight; the pin is annoying | ray + freeze |
| Breaking a pin | unpins, lifts the pin, breaks its force | moves + break |
| What a pin switches off | the pinned knight no longer controls d5 and e4 | ray + freeze + break |
| X-ray / indirect defense | guards d4 through another piece | ray |
| Discovered attack | when the knight moves, the queen is hit | moves + ray |
| Battery | doubling or tripling on a file | ray |
| Defend / overprotect | guards c3, reinforces e4 | control |
| Undefended or loose piece | a2 is undefended | unguarded |
| Looks loose but isn't | the pawn isn't really hanging | moves |
| Tied to defending | the bishop can't leave h6 | control + freeze |
| Removing the defender | attacks the defender of e5 | moves + unguarded + ray |
| Trapped piece | the queen is trapped on f6 | bounce |
| Piece in the way | the queen on g6 blocks ...Ng6 | bounce |
| Choice of recapture | wants to take back with the rook | moves |

## 2. Squares

| Concept | How the books put it | Shown with |
|---|---|---|
| Control of a square | controls d5, tightens the grip on d4 | control |
| Control from a distance | the b7-bishop watches e4 | control |
| Occupying a square v controlling it | stop e4 by sitting on it, or with a pawn | moves + control |
| Outpost / anchor / strong point | an excellent post on d5, bomb-proof e5 | unguarded + moves + control + outpost |
| Weak square / hole | the weakness of d5 | unguarded + moves |
| Weak color complex | weak on the dark squares | unguarded + fill |
| Square taken away | b5 is no longer available | control + bounce |
| Square freed | c3 is freed for the knight | moves |
| Robbed of its best square | the b1-knight loses c3 | bounce |
| Securing a post | ...a5 stops b4, so the knight stays on c5 | moves + control + bounce + outpost |
| No way in | d5 is impenetrable | control + bounce |
| Blockade | blocks the e5-pawn with a piece | moves + freeze |

## 3. Files, ranks and diagonals

| Concept | How the books put it | Shown with |
|---|---|---|
| Open / semi-open file | the rook is useful on the b-file | lane |
| File or diagonal about to open | the f-file will be opened | moves + lane |
| Diagonal open / closed | the long diagonal is rather closed | lane |
| Critical diagonal | a2-g8, d1-h5, h1-a8 | lane |
| Opposing bishops | meet a fianchetto with a fianchetto | ray |
| Closing a line on purpose | d5 or Ne5 shuts the b7-bishop's diagonal | moves + lane |
| Rook lift | the rook swings along the third rank | moves |
| Penetration | enters on the a-file | lane + moves |

## 4. Pawn structure

| Concept | How the books put it | Shown with |
|---|---|---|
| Pawn center / phalanx | pawns side by side on d4 and e4 | control |
| Center pawn v d6-pawn | the better pawn structure | control |
| Pawn chain and its base | attack the base of the chain | control + weak |
| Cramping chain | pawns on d4 and e5 hem Black in | control + bounce |
| Isolated pawn | the isolated d-pawn | weak |
| Artificially isolated | cut off from its neighbors | weak |
| Backward pawn | backward c-pawn on an open file | control + bounce + weak |
| Doubled / shattered pawns | splits or ruins the pawns | break + weak |
| Hanging pawns | can be fine while the squares ahead are held | control |
| Passed / protected passed pawn | an eternal trump | moves |
| Majority | queenside majority | count + moves |
| Minority attack | the b-pawn goes to b5 | moves + weak |
| Pawn as a target | the d6-pawn is a permanent weakness | ray + weak |
| Held-back pawns | the doubled pawns restrain ...d4 | control + bounce |
| Locked center | close the center | freeze |
| Mobile / fluid center | keep the center mobile | moves |
| Overextended center | a big center that collapses once hit | ray + break |
| Liquidated center | the center disappears | moves |
| Named structure | this type of pawn position | jump |
| Structure gives the plan | with d5/e4 v d6/e5, White goes queenside, Black ...f5 | moves + ray |
| Holding with fewer | two pawns hold three | freeze + count |

## 5. Pawn moves with a purpose

| Concept | How the books put it | Shown with |
|---|---|---|
| Break | ...d5, ...c5, f4 | moves + break |
| Freeing / liberating move | ...c5 solves Black's problems | moves + break |
| Break prevented | stops ...d5 for a while | control + bounce |
| Supporting an advance | c3 prepares d4 | control + moves |
| Undermining | hits the base with ...f6 or c4 | ray + break |
| Kicking a piece | h3 drives the bishop back | moves + ray |
| Keeping the tension | delays the capture | ray |
| Fixing pawns | a5 fixes the queenside | moves + control + freeze |
| Gaining space | grabs space on the queenside | moves + fill |
| Pawn storm / steamroller | the pawns start rolling | moves + ray |
| Capture toward the center | recaptures with a pawn | moves |

## 6. Space, activity and good or bad pieces

| Concept | How the books put it | Shown with |
|---|---|---|
| More space | more terrain | fill |
| Cramped position | gets no room | fill + bounce |
| Good / active piece | a tremendous knight | ray |
| Bad / shut-in piece | the c8-bishop is the problem child | bounce |
| Restricted by a pawn | the c6-knight is held by c3 | control + bounce |
| Out of play | the knight on a5 is offside | ray |
| Bishop pair | the two bishops in an open game | ray |
| Opposite of harmony | pieces get in each other's way | bounce |
| Loosely placed pieces | exposed to being hit | weak |

## 7. Development and time

| Concept | How the books put it | Shown with |
|---|---|---|
| Lead in development | several moves ahead | count |
| Natural developing move | brings out the last minor piece | moves |
| Gaining a tempo | hits the queen while developing | moves + ray |
| Losing time | the knight has moved three times | moves |
| Castling short / long | castles long next | moves |
| Castling prevented | Ba3 stops castling | control + bounce |

## 8. King safety

| Concept | How the books put it | Shown with |
|---|---|---|
| King stuck in the center | won't castle for a while | fill + ray |
| Exposed king / broken cover | weakened king position | break + ray |
| Safe king | the fianchetto is the easiest king to defend | control |
| Weak f7 / f2 | the most vulnerable point | weak + ray |
| Kingside attack | pieces pour into the kingside | moves + ray |
| Missing defender | the f6-knight was the key defender | control + unguarded + ray |
| Sacrifice that opens the king | Bxf2+, Bxg6, Nxf7 | moves + break |
| Mating threat | must give up the queen to avoid mate | threat |
| Perpetual check | the attack is worth a draw at least | moves |
| King walk | the king steps to safety by hand | moves |

## 9. Plans

| Concept | How the books put it | Shown with |
|---|---|---|
| Route | knight goes f1, e3, d5 | moves |
| Regrouping | the bishop drops back to c2 | moves |
| Whole setup | Be3, Qd2, long castling, f3 | moves |
| Ordered plan | first a5, then Ne4 and b4 | moves |
| Two or more plans | Black has two different plans | moves |
| Preparing something | Kg2 and doubling come next | moves |
| Preventing something | prophylaxis against ...Ng4 | control + bounce |
| Provoking | tempts the pawns forward | moves + weak |
| Counterplay | Black's chances are on the queenside | moves + ray |
| Race | both sides attack on opposite wings | moves |
| Bind | a cramping grip | fill + bounce |

## 10. Trades and material

| Concept | How the books put it | Shown with |
|---|---|---|
| Wants a trade | must exchange dark-squared bishops | moves |
| Trading the key attacker | without that knight there is no attack | moves + break |
| Avoids a trade | keep the pieces on | moves |
| Trades free the cramped side | each exchange helps Black | moves |
| Winning / losing a pawn | the e4-pawn will fall | moves |
| Sacrifice and what it buys | a pawn for quick development | moves + ray |
| Clinging to a pawn | trying to keep the gambit pawn | moves |
| Giving the pawn back | returns the extra material | moves |

## 11. Threats, tricks and "what if"

| Concept | How the books put it | Shown with |
|---|---|---|
| Threat | now Qb3 is a real threat | threat |
| What if you pass? | if Black does nothing... | threat |
| Threat that isn't real yet | taking e5 fails | moves |
| Trap | sets a nasty trap | moves |
| Works now, not before | that trick no longer works | moves |
| Right moves, wrong order | a3 first allows ...a4 | moves |
| What a move gives up | the drawback is a weak queenside | moves + unguarded |
| In-between move | check first, then recapture | moves |

## 12. Comparisons (pointers that leave the position)

| Concept | How the books put it | Shown with |
|---|---|---|
| Same position by another route | transposes into... | jump |
| With and without a move | better with h3 included | jump |
| Compare another line | unlike the ...Re8 line | jump |
| Compare another opening | like the King's Indian | jump |
| Ideal position | what White dreams of | moves |
| Symmetry and breaking it | Black can copy for a while | moves |
| Colors reversed | the same opening for the other side, a move ahead | jump |

## Left out

- History, opinions, popularity, and verdicts such as "slightly better".
- Items that turned out to be judgments: useful waiting move, where to play, trading a good piece for a bad one, piece imbalance, headed for an endgame, only move, model game.

## Hard cases

| Problem | Example | Suggested handling |
|---|---|---|
| Moves that aren't in the book line | a plan five moves away | make them on the board in a clearly different look, then put the position back |
| Only one side moves | a pawn storm, a knight route | skip the other side's turns with `--` |
| Vague subject | his weak pawns, the queenside | the reader names the exact pawns or squares |
| One paragraph, several positions | Fine's chapter introductions | each note carries its own position |
| Garbled text | scanning errors in Fine | checked against the position, dropped if it fails |
