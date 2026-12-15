import pytest
from django.core.exceptions import ValidationError

from apps.accounts.tests.factories import UserFactory
from apps.audit.models import AuditEvent
from apps.students.models import Family, Guardian, GuardianRelation
from apps.students.services import (
    add_guardian,
    create_family,
    remove_guardian,
    update_family,
    update_guardian,
)
from apps.students.tests.factories import FamilyFactory, GuardianFactory
from apps.tenancy.tests.factories import OrganisationFactory

pytestmark = pytest.mark.django_db


def test_create_family_normalizes_input_and_masks_cnic_in_audit() -> None:
    organisation = OrganisationFactory.create()
    actor = UserFactory.create()

    family = create_family(
        organisation=organisation,
        father_phone="0300 1234567",
        father_name="  Imran Khan ",
        father_cnic="3520212345671",
        actor=actor,
    )

    assert (family.father_phone, family.father_name, family.father_cnic) == (
        "+923001234567",
        "Imran Khan",
        "35202-1234567-1",
    )
    event = AuditEvent.unscoped.get()
    assert (event.action, event.actor, event.target_id) == ("family.created", actor, family.pk)
    assert event.changes["father_cnic"] == [None, "*****-*******-1"]


def test_create_family_rejects_a_father_phone_already_on_record() -> None:
    existing = FamilyFactory.create(father_phone="+923001234567")

    with pytest.raises(ValidationError):
        create_family(
            organisation=existing.organisation, father_phone="03001234567", father_name="Ali"
        )

    assert Family.unscoped.count() == 1


def test_update_family_records_only_what_changed() -> None:
    family = FamilyFactory.create(father_name="Imran", address="Old Town")

    update_family(
        family=family,
        father_phone=family.father_phone,
        father_name="Imran",
        address="Model Town",
    )

    assert AuditEvent.unscoped.get().changes == {"address": ["Old Town", "Model Town"]}


def test_update_family_without_changes_records_nothing() -> None:
    family = FamilyFactory.create(father_cnic="35202-1234567-1")

    update_family(
        family=family,
        father_phone=family.father_phone,
        father_name=family.father_name,
        father_cnic="3520212345671",
    )

    assert not AuditEvent.unscoped.exists()


def test_changing_only_the_cnic_digits_is_still_recorded() -> None:
    family = FamilyFactory.create(father_cnic="35202-1234567-1")

    update_family(
        family=family,
        father_phone=family.father_phone,
        father_name=family.father_name,
        father_cnic="35202-7654321-1",
    )

    family.refresh_from_db()
    assert family.father_cnic == "35202-7654321-1"
    assert AuditEvent.unscoped.get().changes == {
        "father_cnic": ["*****-*******-1", "*****-*******-1"]
    }


def test_father_phone_cannot_move_onto_a_guardian_number() -> None:
    guardian = GuardianFactory.create(phone="+923451234567")

    with pytest.raises(ValidationError) as caught:
        update_family(
            family=guardian.family,
            father_phone="03451234567",
            father_name=guardian.family.father_name,
        )

    assert "father_phone" in caught.value.message_dict


def test_add_guardian_records_the_contact() -> None:
    family = FamilyFactory.create()

    guardian = add_guardian(
        family=family,
        relation=GuardianRelation.MOTHER,
        full_name=" Ayesha ",
        phone="0345-1234567",
        receives_messages=False,
    )

    assert (guardian.organisation_id, guardian.full_name, guardian.phone) == (
        family.organisation_id,
        "Ayesha",
        "+923451234567",
    )
    assert not guardian.receives_messages
    assert AuditEvent.unscoped.get().action == "guardian.added"


def test_a_guardian_cannot_reuse_the_father_phone() -> None:
    family = FamilyFactory.create(father_phone="+923001234567")

    with pytest.raises(ValidationError) as caught:
        add_guardian(
            family=family,
            relation=GuardianRelation.MOTHER,
            full_name="Ayesha",
            phone="03001234567",
        )

    assert "phone" in caught.value.message_dict
    assert not Guardian.unscoped.exists()


def test_a_second_mother_is_rejected_with_a_message() -> None:
    mother = GuardianFactory.create()

    with pytest.raises(ValidationError) as caught:
        add_guardian(
            family=mother.family,
            relation=GuardianRelation.MOTHER,
            full_name="Ayesha",
            phone="03451234500",
        )

    assert caught.value.messages == ["This family already has a mother on record."]


def test_update_guardian_records_changes() -> None:
    guardian = GuardianFactory.create(relation=GuardianRelation.GUARDIAN, full_name="Uncle Bilal")

    update_guardian(
        guardian=guardian,
        relation=GuardianRelation.OTHER,
        full_name="Uncle Bilal",
        phone=guardian.phone,
        cnic="3520212345671",
    )

    assert AuditEvent.unscoped.get().changes == {
        "relation": ["guardian", "other"],
        "cnic": ["", "*****-*******-1"],
    }


def test_remove_guardian_deletes_it_and_keeps_an_audit_trail() -> None:
    guardian = GuardianFactory.create()
    guardian_id = guardian.pk

    remove_guardian(guardian=guardian)

    assert not Guardian.unscoped.exists()
    event = AuditEvent.unscoped.get()
    assert (event.action, event.target_id) == ("guardian.removed", guardian_id)
    assert event.changes["full_name"] == [guardian.full_name, None]
