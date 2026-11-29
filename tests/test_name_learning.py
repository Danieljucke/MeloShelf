"""What MeloShelf learns from a person's own fixes in Needs Review. Lessons only change suggestions."""
from meloshelf.domain.filename_order import OrderHints, order_candidates
from meloshelf.domain.name_learning import (apply_spelling, clean_title, learned_noise, lessons_from, preferred_order)


def kinds(lessons):
    return {(l['kind'], l['value']) for l in lessons}


def test_a_fix_that_follows_artist_then_title_teaches_that_order():
    assert ('order', 'artist_title') in kinds(lessons_from('Burna Boy - Last Last.mp3', 'Last Last', 'Burna Boy'))


def test_a_fix_that_follows_title_then_artist_teaches_the_other_order():
    assert ('order', 'title_artist') in kinds(lessons_from('Last Last - Burna Boy.mp3', 'Last Last', 'Burna Boy'))


def test_a_fix_unrelated_to_the_name_teaches_no_order():
    assert not [l for l in lessons_from('Burna Boy - Last Last.mp3', 'Other Song', 'Someone Else') if l['kind'] == 'order']


def test_text_the_person_removed_from_the_title_is_a_noise_lesson():
    lessons = lessons_from('Burna Boy - Last Last [MP3Juice].mp3', 'Last Last', 'Burna Boy')
    assert ('noise', 'MP3Juice') in kinds(lessons)


def test_noise_after_the_artist_teaches_both_the_order_and_the_noise():
    lessons = lessons_from('Last Last - Burna Boy [MP3Juice].mp3', 'Last Last', 'Burna Boy')
    assert {('order', 'title_artist'), ('noise', 'MP3Juice')} <= kinds(lessons)
    assert not [l for l in lessons if l['kind'] == 'spelling']


def test_a_rewritten_title_is_not_a_noise_lesson():
    lessons = lessons_from('Burna Boy - Last Last.mp3', 'Last Last Remix', 'Burna Boy')
    assert not [l for l in lessons if l['kind'] == 'noise']


def test_a_long_leftover_is_not_taken_for_noise():
    lessons = lessons_from('Band - Song and a whole other sentence here.mp3', 'Song', 'Band')
    assert not [l for l in lessons if l['kind'] == 'noise']


def test_the_persons_spelling_of_the_same_artist_is_a_spelling_lesson():
    lessons = lessons_from('Beyonce - Halo.mp3', 'Halo', 'Beyoncé')
    assert ('spelling', 'Beyoncé') in kinds(lessons)


def test_a_typo_fixed_by_the_person_is_a_spelling_lesson():
    lessons = lessons_from('Burna Bpy - Last Last.mp3', 'Last Last', 'Burna Boy')
    assert ('spelling', 'Burna Boy') in kinds(lessons)


def test_a_different_artist_is_not_a_spelling_lesson():
    lessons = lessons_from('Burna Boy - Last Last.mp3', 'Last Last', 'Wizkid')
    assert not [l for l in lessons if l['kind'] == 'spelling']


def test_the_most_common_order_of_a_folder_wins_and_a_tie_decides_nothing():
    assert preferred_order(['title_artist', 'title_artist', 'artist_title']) == 'title_artist'
    assert preferred_order(['title_artist', 'artist_title']) == ''
    assert preferred_order([]) == ''


def test_noise_is_used_only_once_two_different_files_agree():
    rows = [{'key': 'mp3juice', 'value': 'MP3Juice', 'path': 'a.mp3'},
            {'key': 'mp3juice', 'value': 'MP3Juice', 'path': 'a.mp3'},
            {'key': 'tooxclusive', 'value': 'TooXclusive', 'path': 'b.mp3'},
            {'key': 'tooxclusive', 'value': 'TooXclusive', 'path': 'c.mp3'}]
    assert learned_noise(rows) == {'tooxclusive': 'TooXclusive'}


def test_learned_noise_is_removed_in_any_bracket_and_case():
    noise = {'mp3juice': 'MP3Juice'}
    assert clean_title('Last Last [mp3juice]', noise) == 'Last Last'
    assert clean_title('Last Last (MP3JUICE)', noise) == 'Last Last'
    assert clean_title('Last Last MP3Juice', noise) == 'Last Last'
    assert clean_title('Juice Last', noise) == 'Juice Last'


def test_noise_never_empties_a_title():
    assert clean_title('MP3Juice', {'mp3juice': 'MP3Juice'}) == 'MP3Juice'


def test_a_learned_spelling_is_applied_to_the_same_artist_only():
    spelling = {'beyonce': 'Beyoncé'}
    assert apply_spelling('BEYONCE', spelling) == 'Beyoncé'
    assert apply_spelling('Burna Boy', spelling) == 'Burna Boy'


def test_a_learned_order_settles_an_ambiguous_name():
    found = order_candidates('Last Last - Burna Boy.mp3', OrderHints(preferred_order='title_artist'))
    assert found[0]['order'] == 'title_artist' and found[0]['evidence'] == 'learned'
    assert not found[0]['ambiguous']


def test_stronger_evidence_still_beats_a_learned_order():
    hints = OrderHints({'burna boy': 'tag'}, preferred_order='title_artist')
    found = order_candidates('Burna Boy - Last Last.mp3', hints)
    assert found[0]['order'] == 'artist_title' and found[0]['evidence'] == 'tag'
