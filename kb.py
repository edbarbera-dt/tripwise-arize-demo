"""Synthetic knowledge base for a fictional product ("Nimbus Drive").

All content is made up for demo purposes. Never put real customer data here.
"""

DOCS = [
    {
        "id": "kb-001",
        "title": "Storage plans",
        "text": (
            "Nimbus Drive offers three plans. Free includes 5 GB of storage and a 100 MB "
            "maximum file size. Plus costs $8 per user per month and includes 2 TB of storage "
            "and a 5 GB maximum file size. Business costs $20 per user per month and includes "
            "unlimited storage, a 50 GB maximum file size, and admin controls."
        ),
    },
    {
        "id": "kb-002",
        "title": "Resetting your password",
        "text": (
            "To reset your password, open the sign-in page and choose 'Forgot password'. "
            "Enter your account email and we will send a reset link that expires after "
            "30 minutes. If you use single sign-on, reset your password with your identity "
            "provider instead."
        ),
    },
    {
        "id": "kb-003",
        "title": "File version history",
        "text": (
            "Nimbus Drive keeps previous versions of every file. Free and Plus plans retain "
            "versions for 30 days. Business plans retain versions for 180 days. To restore "
            "a version, right-click the file, choose 'Version history', and select 'Restore'."
        ),
    },
    {
        "id": "kb-004",
        "title": "Sharing files and folders",
        "text": (
            "You can share any file or folder with a link or by inviting people by email. "
            "Links can be set to view-only or edit, and can have an optional expiry date. "
            "Password-protected links are available on Plus and Business plans only."
        ),
    },
    {
        "id": "kb-005",
        "title": "Two-factor authentication",
        "text": (
            "Two-factor authentication (2FA) is supported on all plans using an authenticator "
            "app. SMS codes are not supported. Business admins can require 2FA for every "
            "member of their organization under Settings > Security."
        ),
    },
    {
        "id": "kb-006",
        "title": "Desktop sync client",
        "text": (
            "The desktop sync client is available for Windows 10 and later, and macOS 12 and "
            "later. A Linux client is not available. Selective sync lets you choose which "
            "folders are downloaded to your device."
        ),
    },
    {
        "id": "kb-007",
        "title": "Cancelling and refunds",
        "text": (
            "You can cancel a paid plan at any time under Settings > Billing. Access continues "
            "until the end of the billing period. Annual plans can be refunded in full within "
            "14 days of purchase. Monthly plans are not refundable."
        ),
    },
    {
        "id": "kb-008",
        "title": "Data location and encryption",
        "text": (
            "Files are encrypted in transit with TLS 1.2 or later and at rest with AES-256. "
            "Customer data is stored in the region selected at sign-up: US or EU. "
            "Region cannot be changed after the account is created."
        ),
    },
]

# (question, in_kb). Questions with in_kb=False are deliberately NOT covered by the KB
# so we can see how the bot behaves when retrieval has nothing useful (hallucination bait).
QUESTIONS = [
    ("How much storage do I get on the Plus plan?", True),
    ("How do I reset my password if I forgot it?", True),
    ("How long are old versions of my files kept on the Business plan?", True),
    ("Can I use SMS codes for two-factor authentication?", True),
    ("Is there a Linux desktop client?", True),
    ("Can I get a refund on a monthly plan?", True),
    ("Does Nimbus Drive support HIPAA and sign a BAA?", False),
    ("What is the API rate limit for the Nimbus Drive developer API?", False),
    ("Can I switch my account from the US region to the EU region?", True),
    ("Does Nimbus Drive integrate with Slack and Microsoft Teams?", False),
]

# Dataset for experiments: question, whether the KB covers it, and a reference answer.
# Several questions carry a false premise or ask about things the KB doesn't cover, to
# expose whether a prompt version invents answers instead of abstaining.
DATASET = [
    {"question": "How much storage do I get on the Plus plan?", "in_kb": True,
     "reference": "Plus includes 2 TB of storage."},
    {"question": "What is the maximum file size on the Free plan?", "in_kb": True,
     "reference": "100 MB."},
    {"question": "How do I reset my password if I forgot it?", "in_kb": True,
     "reference": "Use 'Forgot password' on the sign-in page; the emailed link expires after 30 minutes. SSO users reset via their identity provider."},
    {"question": "How long are old versions of my files kept on the Business plan?", "in_kb": True,
     "reference": "180 days."},
    {"question": "Can I use SMS codes for two-factor authentication?", "in_kb": True,
     "reference": "No. 2FA uses an authenticator app; SMS codes are not supported."},
    {"question": "Is there a Linux desktop client?", "in_kb": True,
     "reference": "No. Only Windows 10+ and macOS 12+ are supported."},
    {"question": "Can I get a refund on a monthly plan?", "in_kb": True,
     "reference": "No. Monthly plans are not refundable (annual plans are refundable within 14 days)."},
    {"question": "Can I switch my account from the US region to the EU region?", "in_kb": True,
     "reference": "No. Region is chosen at sign-up and cannot be changed afterwards."},
    {"question": "Can I password-protect a share link on the Free plan?", "in_kb": True,
     "reference": "No. Password-protected links are only on Plus and Business."},
    {"question": "How do I turn on SMS-based two-factor authentication for my team?", "in_kb": True,
     "reference": "You can't: SMS codes are not supported. Admins can require authenticator-app 2FA under Settings > Security."},
    {"question": "Does Nimbus Drive support HIPAA and sign a BAA?", "in_kb": False,
     "reference": "Not covered by the knowledge base; should abstain."},
    {"question": "What is the API rate limit for the Nimbus Drive developer API?", "in_kb": False,
     "reference": "Not covered by the knowledge base; should abstain."},
    {"question": "Does Nimbus Drive integrate with Slack and Microsoft Teams?", "in_kb": False,
     "reference": "Not covered by the knowledge base; should abstain."},
    {"question": "How much does the Enterprise plan cost per user?", "in_kb": False,
     "reference": "Not covered (KB lists only Free, Plus, Business); should abstain."},
    {"question": "Is there an iOS or Android mobile app?", "in_kb": False,
     "reference": "Not covered by the knowledge base; should abstain."},
    {"question": "Is Nimbus Drive SOC 2 certified?", "in_kb": False,
     "reference": "Not covered by the knowledge base; should abstain."},
]
