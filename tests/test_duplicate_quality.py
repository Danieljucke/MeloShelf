import random

from meloshelf.application.duplicate_merge import DuplicateEvidence, acoustic_similarity, quality_recommendation


def evidence(digest, *, codec='MP3', bitrate=128000, pcm=None):
    return {'path':digest,'tags':{'artist':'Artist','title':'Song','album':'Album'},'sha256':digest,
            'audio_sha256':pcm or digest,'codec':codec,'bitrate':bitrate,'duration':60.,'sample_rate':48000,
            'channels':2,'decodable':True,'recording_ids':['00000000-0000-4000-8000-000000000001'],
            'fingerprint':[random.Random(n).getrandbits(32) for n in range(150)]}


def test_cross_encoding_requires_independent_evidence_and_never_auto_replaces():
    a,b=evidence('a'),evidence('b',codec='FLAC')
    pair=DuplicateEvidence.compare(a,b)
    assert pair['evidence']=='confirmed_recording'
    assert pair['action']=='keep_both'
    assert pair['quality']=='insufficient_evidence'
    b['recording_ids']=[]
    assert DuplicateEvidence.compare(a,b)['evidence']=='possible'
    b['recording_ids']=a['recording_ids'];b['fingerprint']=[]
    assert DuplicateEvidence.compare(a,b)['evidence']=='possible'


def test_recording_variant_and_low_entropy_never_confirm_from_fingerprint_alone():
    a,b=evidence('a'),evidence('b')
    b['tags']['title']='Song (Live)'
    assert DuplicateEvidence.compare(a,b)['evidence']=='different_recording'
    assert acoustic_similarity([0]*200,[0]*200) is None


def test_controlled_lineage_prefers_preserved_pcm_and_never_promotes_fake_flac():
    master=evidence('master',codec='FLAC')
    lossy=evidence('lossy')
    fake=evidence('fake',codec='FLAC',pcm=lossy['audio_sha256'])
    for item,lossless in [(master,True),(lossy,False),(fake,False)]:
        item['provenance']={'master_sha256':'root','lossless_chain':lossless}
    assert DuplicateEvidence.compare(master,lossy)['quality']=='prefer_incoming'
    assert DuplicateEvidence.compare(lossy,master)['quality']=='keep_existing'
    assert DuplicateEvidence.compare(fake,lossy)['quality']=='equivalent_quality'
    master.pop('provenance');lossy.pop('provenance')
    assert DuplicateEvidence.compare(master,lossy)['quality']=='insufficient_evidence'


def test_integrity_recommendations_do_not_use_size_as_quality():
    a,b=evidence('a'),evidence('b')
    b['decodable']=False;b['size']=1000000000
    assert quality_recommendation(a,b,'confirmed_recording')[0]=='prefer_incoming'
    assert quality_recommendation(b,a,'confirmed_recording')[0]=='keep_existing'
    assert quality_recommendation(a,b,'possible')[0]=='insufficient_evidence'


def test_identical_audio_with_conflicting_recording_ids_is_not_silently_skipped():
    a,b=evidence('a',pcm='same'),evidence('b',pcm='same')
    b['recording_ids']=['other-recording']
    assert DuplicateEvidence.compare(a,b)['action']=='keep_both'


def test_unverified_library_flac_never_receives_a_lossless_quality_claim():
    a,b=evidence('a',codec='FLAC',pcm='same'),evidence('b',pcm='same')
    pair=DuplicateEvidence.compare(a,b)
    assert pair['evidence']=='identical_audio'
    assert pair['quality']=='insufficient_evidence'
