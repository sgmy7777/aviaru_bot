from __future__ import annotations

import pytest

from app.ai.validator import validate

VALID_POST = """✈️ Россия испытала новый региональный самолёт SJ-100

Опытный образец импортозамещённого самолёта Superjet 100 (SJ-100) совершил очередной
тестовый полёт с аэродрома ЛИИ Громова в Жуковском. Воздушное судно оснащено российскими
двигателями ПД-8 вместо французско-российских SaM146.

По данным ОАК, программа лётных испытаний идёт в штатном режиме. Сертификацию самолёта
планируется завершить в текущем году, после чего начнутся поставки авиакомпаниям.

#авиация #небонаграни #авиапром #SJ100 #импортозамещение"""


class TestValidate:
    def test_valid_post_passes(self):
        ok, reason = validate(VALID_POST)
        assert ok
        assert reason == "ok"

    def test_too_short_fails(self):
        short = "✈️ Короткий текст\n\n#авиация #небонаграни"
        ok, reason = validate(short)
        assert not ok
        assert "too_short" in reason

    def test_missing_aviacia_hashtag_fails(self):
        text = VALID_POST.replace("#авиация", "#aviation")
        ok, reason = validate(text)
        assert not ok
        assert "missing_hashtags" in reason

    def test_missing_nebonagrany_hashtag_fails(self):
        text = VALID_POST.replace("#небонаграни", "#nebonagrany")
        ok, reason = validate(text)
        assert not ok
        assert "missing_hashtags" in reason

    def test_too_long_fails(self):
        long_text = VALID_POST + (" слово" * 400)
        ok, reason = validate(long_text)
        assert not ok
        assert "too_long" in reason

    def test_custom_min_words(self):
        short = "✈️ Текст\n\n#авиация #небонаграни"
        ok, _ = validate(short, min_words=3)
        assert ok

    @pytest.mark.parametrize("missing_tag", ["#авиация", "#небонаграни"])
    def test_each_required_hashtag(self, missing_tag):
        text = VALID_POST.replace(missing_tag, "#другой")
        ok, reason = validate(text)
        assert not ok
        assert missing_tag in reason
