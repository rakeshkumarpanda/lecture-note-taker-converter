from lecturenotes.model import Segment as S
from lecturenotes.voice import filter_my_speech

MEETING = [
    S(0, 20, "Today we cover hash tables and how collisions are handled.", "Meeting"),
    S(20, 30, "So open addressing probes the next free slot.", "Meeting"),
    # silence 30-36 while the student asks
    S(37, 50, "Good question. Chaining keeps a list in each slot instead.", "Meeting"),
    S(50, 60, "Now, can anyone tell me the load factor formula?", "Meeting"),
    # silence 60-66 while the student answers
    S(67, 80, "Exactly right, entries divided by slots.", "Meeting"),
    S(80, 120, "Next we look at resizing the table when it gets full.", "Meeting"),
]


def test_keeps_question_and_answer_drops_side_talk():
    mine = [
        S(5, 8, "hey can you pass me the charger", "Me"),          # teacher still talking: side talk
        S(31, 35, "What happens if two keys land in the same slot?", "Me"),  # asked, teacher replied
        S(61, 65, "It is the number of entries divided by the number of slots", "Me"),  # answered a question
        S(95, 99, "I will order lunch after this class ends okay", "Me"),       # over the teacher: side talk
    ]
    kept, log = filter_my_speech(mine, MEETING)
    texts = [k.text for k in kept]
    assert texts == [mine[1].text, mine[2].text], log


def test_voice_switch_always_wins():
    mine = [S(95, 99, "Let me note this down as an important point", "Me")]
    kept, _ = filter_my_speech(mine, MEETING, forced_spans=[(94, 100)])
    assert kept == mine


def test_no_meeting_sound_keeps_my_speech():
    mine = [S(1, 5, "This is an in-room class recorded on my mic", "Me")]
    kept, _ = filter_my_speech(mine, [])
    assert kept == mine
