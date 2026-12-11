"""Each generated question is tagged with the topic it tests, not every requested topic."""
from app.services.generation_service import question_topics


def test_single_requested_topic_is_used():
    assert question_topics(["Algebra"], None, "Solve x + 1 = 2") == ["Algebra"]


def test_model_declared_topic_wins():
    got = question_topics([".NET", "React Native"], ["react native"], "Which hook stores state?")
    assert got == ["React Native"]


def test_unknown_declared_topic_falls_back_to_text_match():
    got = question_topics([".NET", "React Native"], ["mobile"], "In .NET, which keyword declares an async method?")
    assert got == [".NET"]


def test_no_signal_keeps_all_requested():
    got = question_topics([".NET", "React Native"], None, "What is a compiler?")
    assert got == [".NET", "React Native"]
