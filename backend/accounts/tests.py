"""Unit tests for custom Account, LoginIdentity uniqueness constraints, and L2 AccountPreference."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from accounts.models import Account, AccountPreference, LoginIdentity


class AccountAndIdentityModelTests(TestCase):
    def test_passwordless_account_creation_and_default_display_name(self) -> None:
        acc = Account.objects.create_user()
        self.assertIsNotNone(acc.account_id)
        self.assertTrue(acc.display_name.startswith("本草用户_"))
        self.assertFalse(acc.has_usable_password())
        self.assertTrue(acc.is_usable_account)

    def test_single_account_allows_at_most_one_email_and_one_qq(self) -> None:
        acc = Account.objects.create_user()
        email_id = LoginIdentity.objects.create(
            account=acc,
            provider=LoginIdentity.Provider.EMAIL,
            identifier="  User@Example.COM ",
        )
        self.assertEqual(email_id.identifier, "user@example.com")

        qq_id = LoginIdentity.objects.create(
            account=acc,
            provider=LoginIdentity.Provider.QQ,
            identifier="qq-unionid-001",
        )
        self.assertEqual(qq_id.provider, LoginIdentity.Provider.QQ)

        # Second email on the SAME account must be rejected
        with self.assertRaises((ValidationError, IntegrityError)):
            LoginIdentity.objects.create(
                account=acc,
                provider=LoginIdentity.Provider.EMAIL,
                identifier="second@example.com",
            )

        # Second QQ on the SAME account must be rejected
        with self.assertRaises((ValidationError, IntegrityError)):
            LoginIdentity.objects.create(
                account=acc,
                provider=LoginIdentity.Provider.QQ,
                identifier="qq-unionid-002",
            )

    def test_email_and_qq_cannot_be_shared_across_two_accounts_until_released(self) -> None:
        acc1 = Account.objects.create_user()
        acc2 = Account.objects.create_user()

        LoginIdentity.objects.create(
            account=acc1,
            provider=LoginIdentity.Provider.EMAIL,
            identifier="unique@example.com",
        )
        with self.assertRaises((ValidationError, IntegrityError)):
            LoginIdentity.objects.create(
                account=acc2,
                provider=LoginIdentity.Provider.EMAIL,
                identifier="UNIQUE@example.com",
            )

        # Releasing LoginIdentity allows a brand-new Account to bind the identifier with a new UUID
        LoginIdentity.objects.filter(account=acc1).delete()
        acc3 = Account.objects.create_user()
        rebound = LoginIdentity.objects.create(
            account=acc3,
            provider=LoginIdentity.Provider.EMAIL,
            identifier="unique@example.com",
        )
        self.assertEqual(rebound.account_id, acc3.pk)
        self.assertNotEqual(acc1.account_id, acc3.account_id)

    def test_account_preference_stores_only_l2_user_instructions_with_length_guard(self) -> None:
        acc = Account.objects.create_user()
        pref = AccountPreference.objects.create(
            account=acc,
            user_instructions="请用简洁通俗的语言回答，少用晦涩古文。",
        )
        pref.full_clean()
        self.assertIn("简洁通俗", pref.user_instructions)

        pref.user_instructions = "字" * (AccountPreference.MAX_INSTRUCTIONS_CHARS + 1)
        with self.assertRaises(ValidationError):
            pref.full_clean()
