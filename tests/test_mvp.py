from fastapi.testclient import TestClient
import fitz
from docx import Document
from io import BytesIO

from backend.detection.pipeline import detect
from backend.detection.pipeline import Entity
from backend.detection.grouping import group_entities
from backend.main import app
from backend.protection.masking import mask_selected
from backend.protection.anonymization import protect_selected
from backend.detection.spacy_detector import load_spacy_detector

client = TestClient(app)
client.__enter__()


def test_health():
    health = client.get('/api/health').json()
    assert health['status'] == 'ok'
    assert health['nlp'] == 'enabled'


def test_detect_regex_and_labeled_rules_with_offsets():
    text = 'Name: Ada Lovelace\nEmail: ada@example.org\nPhone: +1 555 123 4567'
    entities = detect(text)
    assert [(e.entity_type, text[e.start:e.end]) for e in entities] == [
        ('PERSON', 'Ada Lovelace'), ('EMAIL', 'ada@example.org'), ('PHONE', '+1 555 123 4567')]


def test_mask_only_selected_value():
    text = 'Contact ada@example.org today.'
    entities = detect(text)
    assert mask_selected(text, entities, [0]) == 'Contact [EMAIL] today.'


def test_upload_and_invalid_file_handling():
    result = client.post('/api/analyze', files={'file': ('note.txt', b'Email: a@b.com', 'text/plain')})
    assert result.status_code == 200 and result.json()['entities'][0]['entity_type'] == 'EMAIL'
    assert client.post('/api/analyze', files={'file': ('bad.exe', b'abc')}).status_code == 415
    assert client.post('/api/analyze', files={'file': ('empty.txt', b'')}).status_code == 400


def test_protection_and_output_enforce_utf8_byte_limits(monkeypatch):
    import backend.main as api

    monkeypatch.setattr(api, 'MAX_UPLOAD_BYTES', 3)
    protect_response = client.post('/api/protect', json={
        'text': 'éé', 'selected': [], 'groups': [],
    })
    assert protect_response.status_code == 413

    monkeypatch.setattr(api, 'MAX_OUTPUT_TEXT_BYTES', 3)
    output_response = client.post('/api/download', json={
        'text': 'éé', 'output_format': 'txt',
    })
    assert output_response.status_code == 413


def test_protection_rejects_invalid_unicode_without_echoing_request_text():
    import json

    response = client.post(
        '/api/protect',
        content=json.dumps({'text': '\ud800', 'selected': []}),
        headers={'Content-Type': 'application/json'},
    )
    assert response.status_code == 422
    assert response.json()['detail'] == 'Request fields are invalid.'
    assert '\ud800' not in response.text


def test_csv_extraction_and_masking_workflow():
    uploaded = client.post('/api/analyze', files={'file': ('contacts.csv', b'name,email\nAda,ada@example.org\n')})
    assert uploaded.status_code == 200
    analyzed = uploaded.json()
    assert 'ada@example.org' in analyzed['text']
    email_index = next(i for i, item in enumerate(analyzed['entities']) if item['entity_type'] == 'EMAIL')
    masked = client.post('/api/mask', json={**analyzed, 'selected': [email_index]})
    assert masked.status_code == 200
    assert masked.json()['text'].endswith('[EMAIL]')


def test_pdf_extraction():
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), 'Email: pdf@example.org')
    content = pdf.tobytes()
    pdf.close()
    response = client.post('/api/analyze', files={'file': ('sample.pdf', content, 'application/pdf')})
    assert response.status_code == 200
    assert response.json()['entities'][0]['entity_type'] == 'EMAIL'


def test_docx_extraction():
    document = Document()
    document.add_paragraph('Email: word@example.org')
    buffer = BytesIO()
    document.save(buffer)
    response = client.post('/api/analyze', files={'file': ('sample.docx', buffer.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
    assert response.status_code == 200
    assert response.json()['entities'][0]['entity_text'] == 'word@example.org'


def test_scorecard_labeled_values_and_exact_offsets():
    text = (
        'ACADEMIC SCORECARD\nFirst Name : Meera\nLast Name: Nair\n'
        'Registration Number: 24CS/1087\nStudent ID: PG-2025-0042\n'
        'Email: meera.nair@example.in\nMobile: +91 98765 43210\n'
        'Date of Birth:\n14/08/2005\nSemester 1: 87%\nMathematics: 92'
    )
    entities = detect(text)
    expected = [
        ('PERSON', 'Meera Nair'), ('STUDENT_ID', '24CS/1087'),
        ('STUDENT_ID', 'PG-2025-0042'), ('EMAIL', 'meera.nair@example.in'),
        ('PHONE', '+91 98765 43210'), ('DATE_OF_BIRTH', '14/08/2005'),
    ]
    assert [(e.entity_type, e.public(text)['entity_text']) for e in entities] == expected
    assert all(text[e.start:e.end] for e in entities)
    assert not any(text[e.start:e.end] in {'87%', '92'} for e in entities)


def test_scorecard_label_variations_and_next_line_values():
    text = 'Student Name\n  Ananya Rao\nRegister No: 23ME1098\nDOB: 02-03-2004\nPhone: 09876543210'
    entities = detect(text)
    assert [(e.entity_type, text[e.start:e.end]) for e in entities] == [
        ('PERSON', 'Ananya Rao'), ('STUDENT_ID', '23ME1098'),
        ('DATE_OF_BIRTH', '02-03-2004'), ('PHONE', '09876543210'),
    ]


def test_indian_phone_variants_and_existing_international_phone():
    text = 'Mobile: 9876543210\nPhone: +91-98765-43210\nPhone: 0091 98765 43210\nPhone: +1 555 123 4567'
    entities = detect(text)
    assert [(e.entity_type, text[e.start:e.end]) for e in entities] == [
        ('PHONE', '9876543210'), ('PHONE', '+91-98765-43210'),
        ('PHONE', '0091 98765 43210'), ('PHONE', '+1 555 123 4567'),
    ]


def test_student_id_requires_context_and_duplicate_overlap_is_consolidated():
    text = 'Marks: 92\nRegistration No: 23CS1001\nEmail: student@example.org'
    entities = detect(text)
    assert [(e.entity_type, text[e.start:e.end]) for e in entities] == [
        ('STUDENT_ID', '23CS1001'), ('EMAIL', 'student@example.org')]
    assert len({(e.start, e.end) for e in entities}) == len(entities)


def test_same_line_multiple_labels_do_not_swallow_following_field():
    text = 'Full Name: Devika Shah  Student ID: 24IT0091'
    entities = detect(text)
    assert [(e.entity_type, text[e.start:e.end]) for e in entities] == [
        ('PERSON', 'Devika Shah'), ('STUDENT_ID', '24IT0091')]


def test_adjacent_first_and_last_names_are_one_entity_with_disjoint_offsets():
    text = 'First Name: Ananya\nLast Name: Sharma\nCourse: Physics'
    entity, = detect(text)
    assert entity.entity_type == 'PERSON'
    assert entity.public(text)['entity_text'] == 'Ananya Sharma'
    assert entity.segments == ((text.index('Ananya'), text.index('Ananya') + 6),
                               (text.index('Sharma'), text.index('Sharma') + 6))
    assert mask_selected(text, [entity], [0]) == 'First Name: [PERSON]\nLast Name: [PERSON]\nCourse: Physics'
    response = client.post('/api/mask', json={
        'text': text, 'entities': [entity.public(text)], 'selected': [0],
    })
    assert response.status_code == 200
    assert response.json()['text'] == 'First Name: [PERSON]\nLast Name: [PERSON]\nCourse: Physics'


def test_first_and_last_names_are_not_merged_across_unrelated_field():
    text = 'First Name: Ananya\nEmail: person@example.org\nLast Name: Sharma'
    people = [entity for entity in detect(text) if entity.entity_type == 'PERSON']
    assert [entity.public(text)['entity_text'] for entity in people] == ['Ananya', 'Sharma']


def test_dob_label_variations_and_supported_date_formats():
    text = ('Date of Birth: 15/08/2004\nDOB: 15-08-2004\nBirth Date: 2004-08-15\n'
            'Date of Birth (DOB): 15/08/2004')
    entities = [entity for entity in detect(text) if entity.entity_type == 'DATE_OF_BIRTH']
    assert [entity.public(text)['entity_text'] for entity in entities] == [
        '15/08/2004', '15-08-2004', '2004-08-15', '15/08/2004']


def test_invalid_and_malformed_dates_are_rejected():
    text = 'DOB: 31/02/2004\nBirth Date: 2024-13-01\nDate of Birth: 15082004\nMarks: 15/08/2004'
    assert not [entity for entity in detect(text) if entity.entity_type == 'DATE_OF_BIRTH']


def test_entity_results_do_not_expose_uncalibrated_confidence():
    response = client.post('/api/analyze', files={'file': ('record.txt', b'First Name: Ananya\nLast Name: Sharma\nEmail: a@example.com')})
    assert response.status_code == 200
    assert all('score' not in entity and 'confidence' not in entity for entity in response.json()['entities'])


def test_spacy_detects_supported_entity_types_with_exact_offsets():
    import spacy

    assert not spacy.prefer_gpu()
    detector = load_spacy_detector()
    assert detector is not None
    text = 'John Smith works at Microsoft in London.'
    found = detector.detect(text)
    expected = [('PERSON', 'John Smith'), ('ORG', 'Microsoft'), ('LOCATION', 'London')]
    assert [(entity.entity_type, text[entity.start:entity.end]) for entity in found] == expected
    assert all(entity.source == 'nlp' for entity in found)


def test_spacy_integrates_without_replacing_regex_or_rule_entities():
    detector = load_spacy_detector()
    assert detector is not None
    text = 'Name: Ananya Sharma\nEmail: ananya@example.com\nShe works in London.'
    found = detect(text, detector)
    values = [(entity.entity_type, entity.public(text)['entity_text'], entity.source) for entity in found]
    assert ('PERSON', 'Ananya Sharma', 'rule') in values
    assert ('EMAIL', 'ananya@example.com', 'rule') in values
    assert ('LOCATION', 'London', 'nlp') in values
    assert len({(entity.start, entity.end) for entity in found}) == len(found)


def test_overlapping_nlp_person_does_not_break_full_name_masking():
    detector = load_spacy_detector()
    assert detector is not None
    text = 'First Name: Ananya\nLast Name: Sharma\nEmail: ananya@example.com'
    found = detect(text, detector)
    person = next(entity for entity in found if entity.entity_type == 'PERSON')
    assert person.public(text)['entity_text'] == 'Ananya Sharma'
    assert person.source == 'rule'
    masked = mask_selected(text, found, [found.index(person)])
    assert masked == 'First Name: [PERSON]\nLast Name: [PERSON]\nEmail: ananya@example.com'


def test_spacy_unavailable_falls_back_cleanly(monkeypatch):
    import spacy

    def unavailable(_model_name):
        raise OSError('model missing')

    monkeypatch.setattr(spacy, 'load', unavailable)
    assert load_spacy_detector() is None
    assert [(entity.entity_type, entity.public('Email: a@example.com')['entity_text'])
            for entity in detect('Email: a@example.com', None)] == [('EMAIL', 'a@example.com')]


def test_spacy_validation_handles_reported_classification_conflicts():
    detector = load_spacy_detector()
    assert detector is not None
    text = ('Tamil Nadu; Ananya Sharma; 01/05/2026 and 30/06/2026; Student Information; '
            'Project Information; Bachelor of Technology; TXT, CSV and PDF; '
            'Blue Horizon Technologies is based in Hyderabad.')
    found = detector.detect(text)
    rendered = [(entity.entity_type, entity.public(text)['entity_text']) for entity in found]
    assert ('LOCATION', 'Tamil Nadu') in rendered
    assert ('PERSON', 'Ananya Sharma') in rendered
    assert ('ORG', 'Blue Horizon Technologies') in rendered
    assert ('LOCATION', 'Hyderabad') in rendered
    assert not any(value in {'01/05/2026', '30/06/2026', 'Student Information',
                             'Project Information', 'Bachelor of Technology', 'TXT', 'CSV', 'PDF'}
                   for _, value in rendered)


def test_person_classification_wins_exact_span_location_conflict():
    text = 'Name: Ananya'

    class ConflictingNLP:
        def detect(self, value):
            start = value.index('Ananya')
            return [Entity('LOCATION', start, start + len('Ananya'), 'nlp',
                           methods=('nlp',), original_label='GPE')]

    found = detect(text, ConflictingNLP())
    person, = [entity for entity in found if entity.start == text.index('Ananya')]
    assert person.entity_type == 'PERSON'
    assert set(person.public(text)['methods']) == {'rule', 'nlp'}


def test_contained_partial_person_and_location_spans_are_suppressed_only_at_same_position():
    text = 'Rahul Verma and Rahul Verma'

    class OverlappingNLP:
        def detect(self, value):
            first = value.index('Rahul Verma')
            second = value.rindex('Rahul Verma')
            return [
                Entity('PERSON', first, first + 11, 'nlp', methods=('nlp',), original_label='PERSON'),
                Entity('LOCATION', first, first + 5, 'nlp', methods=('nlp',), original_label='GPE'),
                Entity('PERSON', first + 6, first + 11, 'nlp', methods=('nlp',), original_label='PERSON'),
                Entity('PERSON', second, second + 11, 'nlp', methods=('nlp',), original_label='PERSON'),
            ]

    entities = detect(text, OverlappingNLP())
    assert [(entity.entity_type, text[entity.start:entity.end]) for entity in entities] == [
        ('PERSON', 'Rahul Verma'), ('PERSON', 'Rahul Verma')]
    assert entities[0].start != entities[1].start


def test_reported_locations_remain_locations():
    detector = load_spacy_detector()
    text = 'Hyderabad, Telangana; Bengaluru; Chennai; India.'
    locations = [entity.public(text)['entity_text'] for entity in detector.detect(text)
                 if entity.entity_type == 'LOCATION']
    assert {'Hyderabad', 'Telangana', 'Bengaluru', 'Chennai', 'India'} <= set(locations)


def test_full_name_is_not_returned_as_partial_location_entities():
    detector = load_spacy_detector()
    text = 'Ananya Sharma lives in Hyderabad.'
    people_and_places = detector.detect(text)
    assert [(entity.entity_type, entity.public(text)['entity_text']) for entity in people_and_places] == [
        ('PERSON', 'Ananya Sharma'), ('LOCATION', 'Hyderabad')]


def test_organization_validation_keeps_named_institution_and_company():
    detector = load_spacy_detector()
    text = ('Blue Horizon Technologies partnered with SRM Institute of Science and Technology. '
            'Institute of Technology and Research is another institution.')
    found = detector.detect(text)
    rendered = [(entity.entity_type, entity.public(text)['entity_text']) for entity in found]
    assert ('ORG', 'Blue Horizon Technologies') in rendered
    assert ('ORG', 'SRM Institute of Science and Technology') in rendered
    assert ('ORG', 'Institute of Technology and Research') in rendered


def test_generic_document_heading_and_discipline_are_not_organizations():
    detector = load_spacy_detector()
    text = 'Computer Science and Engineering\nAdditional Identification Information'
    found = detector.detect(text)
    assert not any(entity.entity_type == 'ORG' for entity in found)


def test_explicit_academic_department_is_retained_as_organization():
    detector = load_spacy_detector()
    for text in ('the Department of Computer Science and Engineering',
                 'the Department of Information Technology'):
        assert any(entity.entity_type == 'ORG' and entity.public(text)['entity_text'] == text
                   for entity in detector.detect(text))


def test_spacy_spans_stop_at_line_boundaries_in_academic_documents():
    detector = load_spacy_detector()
    text = ('Name: Rahul Verma\nFull Name: Rahul Verma\n'
            'the Department of Information Technology\nLocations: Hyderabad')
    entities = detect(text, detector)
    values = [(entity.entity_type, entity.public(text)['entity_text']) for entity in entities]
    assert ('PERSON', 'Rahul Verma') in values
    assert not any(entity.entity_type == 'PERSON' and entity.public(text)['entity_text'] == 'Verma'
                   for entity in entities)
    assert ('ORG', 'the Department of Information Technology') in values
    assert ('LOCATION', 'Hyderabad') in values
    assert not any('Locations:' in value for _, value in values)


def test_grouped_ui_defaults_to_unselected():
    from pathlib import Path

    page = Path('frontend/index.html').read_text(encoding='utf-8')
    script = Path('frontend/script.js').read_text(encoding='utf-8')
    assert 'checkBox.checked = false' in script or 'checkbox.checked = false' in script
    assert 'id="select-all" type="checkbox"' in page
    assert 'function syncSelectAll()' in script


def test_exact_duplicate_span_merges_methods_and_original_label():
    text = 'a@example.com'

    class DuplicateNLP:
        def detect(self, value):
            return [Entity('EMAIL', 0, len(value), 'nlp', methods=('nlp',), original_label='ORG')]

    found = detect(text, DuplicateNLP())
    assert len(found) == 1
    assert found[0].entity_type == 'EMAIL'
    assert set(found[0].public(text)['methods']) == {'regex', 'nlp'}
    assert found[0].original_label == 'ORG'


def test_grouping_repeated_emails_merges_methods_once_per_span():
    text = 'Email: repeat@example.com. Again repeat@example.com.'
    found = detect(text)
    groups = group_entities(text, found)
    email, = [group for group in groups if group.entity_type == 'EMAIL']
    assert email.entity_text == 'repeat@example.com'
    assert email.occurrence_count == 2
    assert set(email.methods) == {'regex', 'rule'}
    assert [item.start for item in email.occurrences] == [text.index('repeat'), text.rindex('repeat')]


def test_grouping_separates_categories_and_preserves_similar_distinct_names():
    text = 'Ananya Sharma and Ananya Sharma are examples.'
    entities = [Entity('PERSON', 0, 13, 'rule'),
                Entity('PERSON', 18, 31, 'nlp'),
                Entity('ORG', 0, 13, 'nlp')]
    groups = group_entities(text, entities)
    assert len(groups) == 2
    person, = [group for group in groups if group.entity_type == 'PERSON']
    organization, = [group for group in groups if group.entity_type == 'ORG']
    assert person.occurrence_count == 2
    assert set(person.methods) == {'rule', 'nlp'}
    assert organization.occurrence_count == 1


def test_repeated_rule_detected_full_names_form_one_group():
    text = 'Name: Ananya Sharma\nName: Ananya Sharma'
    groups = group_entities(text, detect(text))
    person, = [group for group in groups if group.entity_type == 'PERSON']
    assert person.entity_text == 'Ananya Sharma'
    assert person.occurrence_count == 2
    assert person.occurrences[0].start != person.occurrences[1].start


def test_grouped_masking_masks_every_distinct_occurrence_once():
    text = 'repeat@example.com, then repeat@example.com.'
    found = detect(text)
    group, = [item for item in group_entities(text, found) if item.entity_type == 'EMAIL']
    payload = group.public(text)
    response = client.post('/api/mask', json={'text': text, 'groups': [payload], 'selected': [0]})
    assert response.status_code == 200
    assert response.json()['text'] == '[EMAIL], then [EMAIL].'


def test_repeated_phones_group_by_value_and_mask_all_occurrences():
    text = 'Mobile: +91 98765 43210; alternate +91 98765 43210.'
    groups = group_entities(text, detect(text))
    phone, = [group for group in groups if group.entity_type == 'PHONE']
    assert phone.occurrence_count == 2
    assert len({(item.start, item.end) for item in phone.occurrences}) == 2
    assert mask_selected(text, list(phone.occurrences), list(range(phone.occurrence_count))) == \
        'Mobile: [PHONE]; alternate [PHONE].'


def test_overlapping_selected_spans_are_masked_without_duplicate_replacement():
    text = 'Ananya Sharma'
    entities = [Entity('PERSON', 0, len(text), 'rule'), Entity('PERSON', 0, 6, 'nlp')]
    assert mask_selected(text, entities, [0, 1]) == '[PERSON]'


def _text_from_download(output_format, content):
    if output_format == 'txt':
        return content.decode('utf-8')
    if output_format == 'docx':
        document = Document(BytesIO(content))
        return '\n'.join(paragraph.text for paragraph in document.paragraphs)
    with fitz.open(stream=content, filetype='pdf') as document:
        return '\n'.join(page.get_text() for page in document)


def _normalized_whitespace(value):
    return ' '.join(value.replace('\u00a0', ' ').split())


def test_download_generates_all_formats_with_correct_mime_and_filename():
    protected = 'Name: [PERSON]\nEmail: [EMAIL]\nCaf\u00e9 \u2014 \u20b9'
    expected_mime = {
        'txt': 'text/plain; charset=utf-8',
        'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'pdf': 'application/pdf',
    }
    for output_format, mime_type in expected_mime.items():
        response = client.post('/api/download', json={
            'text': protected, 'output_format': output_format.upper(),
        })
        assert response.status_code == 200
        assert response.headers['content-type'] == mime_type
        assert response.headers['content-disposition'] == \
            f'attachment; filename="privacyguard-masked.{output_format}"'
        rendered = _text_from_download(output_format, response.content)
        assert '[PERSON]' in rendered and '[EMAIL]' in rendered
        assert '\u00e9' in rendered and '\u20b9' in rendered
        if output_format == 'txt':
            assert rendered == protected
        elif output_format == 'docx':
            assert rendered == protected
        else:
            assert _normalized_whitespace(rendered) == _normalized_whitespace(protected)


def test_output_preserves_paragraphs_line_breaks_and_unicode_characters():
    source = 'First paragraph\nSecond line\n\nThird: Caf\u00e9 \u2014 \u20b9'
    txt = client.post('/api/download', json={'text': source, 'output_format': 'txt'})
    docx = client.post('/api/download', json={'text': source, 'output_format': 'docx'})
    pdf = client.post('/api/download', json={'text': source, 'output_format': 'pdf'})
    assert txt.content.decode('utf-8') == source
    assert _text_from_download('docx', docx.content) == source
    pdf_text = _text_from_download('pdf', pdf.content)
    normalized_pdf = _normalized_whitespace(pdf_text)
    assert all(part in normalized_pdf for part in ('First paragraph', 'Second line', 'Third:', 'Caf\u00e9', '\u20b9'))


def test_pdf_output_wraps_long_documents_across_pages_without_losing_content():
    source = '\n'.join(
        f'Paragraph {index:03d}: ' + ('readable wrapped content with complete details. ' * 12)
        for index in range(1, 121)
    ) + '\nFINAL-PAGE-MARKER'
    response = client.post('/api/download', json={'text': source, 'output_format': 'pdf'})
    assert response.status_code == 200
    with fitz.open(stream=response.content, filetype='pdf') as document:
        assert len(document) > 1
        extracted = '\n'.join(page.get_text() for page in document)
    assert _normalized_whitespace(extracted) == _normalized_whitespace(source)
    assert 'FINAL-PAGE-MARKER' in extracted


def test_empty_document_generates_valid_outputs_in_all_formats():
    for output_format in ('txt', 'docx', 'pdf'):
        response = client.post('/api/download', json={'text': '', 'output_format': output_format})
        assert response.status_code == 200
        if output_format == 'txt':
            assert response.content == b''
        elif output_format == 'docx':
            assert Document(BytesIO(response.content)).paragraphs
        else:
            with fitz.open(stream=response.content, filetype='pdf') as document:
                assert len(document) == 1


def test_invalid_output_format_returns_clear_validation_error():
    response = client.post('/api/download', json={'text': 'protected', 'output_format': 'rtf'})
    assert response.status_code == 422
    assert response.json()['detail'] == 'Output format must be TXT, DOCX, or PDF.'


def test_output_generation_failure_returns_meaningful_error(monkeypatch):
    def fail_generation(_text, _output_format):
        raise RuntimeError('writer failure')

    monkeypatch.setattr('backend.main.generate_output', fail_generation)
    response = client.post('/api/download', json={'text': 'protected', 'output_format': 'docx'})
    assert response.status_code == 500
    assert 'Could not generate the requested DOCX document.' == response.json()['detail']


def test_same_masked_result_can_be_downloaded_from_each_supported_input_format():
    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), 'Email: cross@example.org\nNotes: protected sample')
    pdf_bytes = pdf.tobytes()
    pdf.close()
    word = Document()
    word.add_paragraph('Email: cross@example.org')
    word.add_paragraph('Notes: protected sample')
    word_buffer = BytesIO()
    word.save(word_buffer)

    input_files = [
        ('txt', b'Email: cross@example.org\nNotes: protected sample', 'text/plain'),
        ('csv', b'Email, Notes\ncross@example.org, protected sample', 'text/csv'),
        ('pdf', pdf_bytes, 'application/pdf'),
        ('docx', word_buffer.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
    ]
    for extension, content, media_type in input_files:
        analyzed_response = client.post('/api/analyze', files={
            'file': (f'sample.{extension}', content, media_type),
        })
        assert analyzed_response.status_code == 200
        analyzed = analyzed_response.json()
        email_group = next(index for index, group in enumerate(analyzed['groups'])
                           if group['entity_type'] == 'EMAIL')
        masked_response = client.post('/api/mask', json={
            'text': analyzed['text'], 'groups': analyzed['groups'], 'selected': [email_group],
        })
        assert masked_response.status_code == 200
        protected = masked_response.json()['text']
        assert '[EMAIL]' in protected and 'cross@example.org' not in protected

        normalized_results = []
        for output_format in ('txt', 'docx', 'pdf'):
            generated = client.post('/api/download', json={
                'text': protected, 'output_format': output_format,
            })
            assert generated.status_code == 200
            rendered = _text_from_download(output_format, generated.content)
            assert '[EMAIL]' in rendered and 'cross@example.org' not in rendered
            normalized_results.append(_normalized_whitespace(rendered))
        assert len(set(normalized_results)) == 1


def test_frontend_assets_expose_output_format_selection_and_download_flow():
    page = client.get('/')
    script = client.get('/script.js')
    assert page.status_code == script.status_code == 200
    assert 'name="output-format" value="txt"' in page.text
    assert 'value="docx"' in page.text and 'value="pdf"' in page.text
    assert 'name="protection-method" value="mask"' in page.text
    assert all(f'value="{method}"' in page.text
               for method in ('redact', 'partial', 'pseudonymize'))
    assert 'id="select-all" type="checkbox"' in page.text
    assert 'click and drag across the group rows' in page.text
    assert 'selectAll.addEventListener(\'change\'' in script.text
    assert 'entityList.addEventListener(\'pointerover\'' in script.text
    assert 'document.addEventListener(\'pointerup\'' in script.text
    assert "entityList.querySelectorAll('input[type=\"checkbox\"]:checked')" in script.text
    assert "fetch('/api/download'" in script.text
    assert "jsonRequest('/api/protect'" in script.text
    assert 'value="encrypt"' in page.text
    assert 'privacyguard-${suffix}.${outputFormat}' in script.text


def test_full_redaction_and_partial_masking_preserve_separators():
    text = 'Ananya Sharma, DOB 15/08/2004'
    person = Entity('PERSON', 0, 13, 'rule')
    date_start = text.index('15/08/2004')
    dob = Entity('DATE_OF_BIRTH', date_start, date_start + len('15/08/2004'), 'rule')
    assert protect_selected(text, [person], [0], 'redact') == '[REDACTED], DOB 15/08/2004'
    assert protect_selected(text, [person], [0], 'partial') == 'An**** Sh****, DOB 15/08/2004'
    assert protect_selected(text, [dob], [0], 'redact') == 'Ananya Sharma, DOB [REDACTED]'


def test_pseudonyms_repeat_for_normalized_values_and_differ_for_entities():
    text = 'Ananya Sharma / ANANYA   SHARMA / Rahul Verma'
    entities = [
        Entity('PERSON', 0, len('Ananya Sharma'), 'rule'),
        Entity('PERSON', text.index('ANANYA'), text.index('ANANYA') + len('ANANYA   SHARMA'), 'nlp'),
        Entity('PERSON', text.index('Rahul'), len(text), 'rule'),
    ]
    protected = protect_selected(text, entities, [0, 1, 2], 'pseudonymize')
    assert protected == 'PERSON_001 / PERSON_001 / PERSON_002'


def test_pseudonym_categories_are_separate_and_values_are_not_in_tokens():
    text = 'Person: Ananya; Organization: Ananya'
    person_start = text.index('Ananya')
    organization_start = text.rindex('Ananya')
    entities = [
        Entity('PERSON', person_start, person_start + 6, 'rule'),
        Entity('ORG', organization_start, organization_start + 6, 'nlp'),
    ]
    protected = protect_selected(text, entities, [0, 1], 'pseudonymize')
    assert protected == 'Person: PERSON_001; Organization: ORG_001'
    assert 'Ananya' not in protected


def test_disjoint_segments_preserve_labels_and_line_breaks_for_all_methods():
    text = 'First Name: Ananya\nLast Name: Sharma\nCourse: Physics'
    first_start = text.index('Ananya')
    last_start = text.index('Sharma')
    full_name = Entity(
        'PERSON', first_start, last_start + len('Sharma'), 'rule',
        segments=((first_start, first_start + len('Ananya')),
                  (last_start, last_start + len('Sharma'))),
    )
    assert protect_selected(text, [full_name], [0], 'redact') == \
        'First Name: [REDACTED]\nLast Name: [REDACTED]\nCourse: Physics'
    assert protect_selected(text, [full_name], [0], 'partial') == \
        'First Name: An****\nLast Name: Sh****\nCourse: Physics'
    assert protect_selected(text, [full_name], [0], 'pseudonymize') == \
        'First Name: PERSON_001\nLast Name: PERSON_001\nCourse: Physics'


def test_overlapping_spans_are_resolved_before_each_protection_method():
    text = 'Ananya Sharma'
    entities = [Entity('PERSON', 0, len(text), 'rule'), Entity('PERSON', 0, 6, 'nlp')]
    assert protect_selected(text, entities, [0, 1], 'redact') == '[REDACTED]'
    assert protect_selected(text, entities, [0, 1], 'partial') == 'An**** Sh****'
    assert protect_selected(text, entities, [0, 1], 'pseudonymize') == 'PERSON_001'


def test_protect_api_applies_selected_groups_and_exposes_no_mapping():
    text = 'Name: Ananya Sharma\nName: Ananya Sharma\nName: Rahul Verma'
    groups = [group.public(text) for group in group_entities(text, detect(text))]
    person_groups = [index for index, group in enumerate(groups) if group['entity_type'] == 'PERSON']
    response = client.post('/api/protect', json={
        'text': text, 'groups': groups, 'selected': person_groups,
        'protection_method': 'pseudonymize',
    })
    assert response.status_code == 200
    assert set(response.json()) == {'text'}
    assert response.json()['text'] == \
        'Name: PERSON_001\nName: PERSON_001\nName: PERSON_002'


def test_all_protection_methods_feed_the_same_three_output_adapters():
    text = 'Name: Ananya Sharma\nName: Ananya Sharma\nName: Rahul Verma'
    groups = [group.public(text) for group in group_entities(text, detect(text))]
    selected = [index for index, group in enumerate(groups) if group['entity_type'] == 'PERSON']
    expected_by_method = {
        'mask': 'Name: [PERSON]\nName: [PERSON]\nName: [PERSON]',
        'redact': 'Name: [REDACTED]\nName: [REDACTED]\nName: [REDACTED]',
        'partial': 'Name: An**** Sh****\nName: An**** Sh****\nName: Ra*** Ve***',
        'pseudonymize': 'Name: PERSON_001\nName: PERSON_001\nName: PERSON_002',
    }
    for method, expected in expected_by_method.items():
        protected_response = client.post('/api/protect', json={
            'text': text, 'groups': groups, 'selected': selected,
            'protection_method': method,
        })
        assert protected_response.status_code == 200
        protected_text = protected_response.json()['text']
        assert protected_text == expected
        rendered_formats = []
        for output_format in ('txt', 'docx', 'pdf'):
            generated = client.post('/api/download', json={
                'text': protected_text,
                'output_format': output_format,
                'protection_method': method,
            })
            assert generated.status_code == 200
            assert f'privacyguard-' in generated.headers['content-disposition']
            rendered = _text_from_download(output_format, generated.content)
            if output_format == 'pdf':
                rendered = _normalized_whitespace(rendered)
                expected_rendered = _normalized_whitespace(expected)
            else:
                expected_rendered = expected
            assert rendered == expected_rendered
            rendered_formats.append(_normalized_whitespace(rendered))
        assert len(set(rendered_formats)) == 1


def test_invalid_protection_method_is_rejected_by_protection_and_download_apis():
    response = client.post('/api/protect', json={
        'text': 'Name: Ada', 'entities': [], 'selected': [], 'protection_method': 'encrypt',
    })
    assert response.status_code == 422
    download = client.post('/api/download', json={
        'text': 'protected', 'output_format': 'txt', 'protection_method': 'encrypt',
    })
    assert download.status_code == 422


def test_download_filename_identifies_protection_method():
    response = client.post('/api/download', json={
        'text': 'PERSON_001', 'output_format': 'txt', 'protection_method': 'pseudonymize',
    })
    assert response.status_code == 200
    assert response.headers['content-disposition'] == \
        'attachment; filename="privacyguard-pseudonymized.txt"'
