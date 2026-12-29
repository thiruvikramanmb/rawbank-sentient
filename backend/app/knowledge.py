"""Short written guidance. These cards are searched by meaning (embeddings), next to the alert cards."""

PLAYBOOK = {
    "ACCOUNT_TAKEOVER": {"name": "possible account takeover", "meaning": "Someone else may be using the customer's login. Typical signs: failed logins, password reset, new device, then a payment to a new beneficiary.",
        "innocent": "The customer changed phone and forgot the password.",
        "steps": ["Call the customer on the number already on file, not a new one.", "Ask if they reset the password and if they know the new device.", "Ask if they know the beneficiary.", "Review the other payments made from the same device."]},
    "CREDENTIAL_RESET_ABUSE": {"name": "possible credential-reset abuse", "meaning": "A password reset or SIM change happened shortly before money left the account.",
        "innocent": "The customer forgot the password and reset it.", "steps": ["Confirm the reset with the customer by call-back.", "Check when the SIM was changed.", "Ask if they know the beneficiary."]},
    "NEW_BENEFICIARY_HIGH_VALUE": {"name": "a possible unauthorised or tricked payment to a new beneficiary", "meaning": "A large payment goes to a beneficiary added the same day.",
        "innocent": "A one-time purchase such as a car, land or a hospital bill.", "steps": ["Ask the customer what the payment is for.", "Ask for an invoice or contract if the amount is high.", "Check if other customers paid the same beneficiary."]},
    "VELOCITY_BURST": {"name": "a possible velocity burst", "meaning": "Many payments in a few minutes. This can mean an attacker is emptying the account in small steps.",
        "innocent": "A shop owner paying several people at once.", "steps": ["Add up the total that left in the hour.", "Check if all payments went to the same beneficiary.", "Ask the customer to confirm the group of payments."]},
    "IMPOSSIBLE_TRAVEL": {"name": "possible card or credential misuse from two places", "meaning": "Two transactions are too far apart for the time between them.",
        "innocent": "A family member uses a second card, or the location was recorded wrongly.", "steps": ["Ask where the customer and the card are now.", "Check both terminals.", "Consider a new card if the customer did not travel."]},
    "SHARED_DEVICE": {"name": "a possible shared-device fraud ring", "meaning": "One device is used on several customers' accounts.",
        "innocent": "A family phone or a shop phone.", "steps": ["List all accounts used on the device.", "Check if the customers are related.", "Check if they paid the same beneficiary."]},
    "MULE_BENEFICIARY": {"name": "a possible mule beneficiary", "meaning": "Many unrelated customers pay the same person in a short time. The account may collect stolen money.",
        "innocent": "A school, landlord or community fund.", "steps": ["Review all senders of the last 30 days.", "Check how long each sender has known the beneficiary.", "Send the network to Tier 2 if the senders are not related."]},
    "CARD_NOT_PRESENT": {"name": "possible card-not-present misuse", "meaning": "Card details were used online with unusual value, device or location.",
        "innocent": "The customer shops online while travelling, or uses a VPN.", "steps": ["Ask the customer if they made the online purchase.", "Check the shop and the IP country.", "Consider replacing the card if they deny it."]},
    "CORPORATE_APPROVAL_ANOMALY": {"name": "a corporate approval problem", "meaning": "A company payment does not have all its approvals. This is a workflow problem first. It is not proof of fraud.",
        "innocent": "The second approver is late.", "steps": ["Keep the payment on hold until approvals are complete.", "Contact the approver through a known company contact.", "Compare the supplier's details with older invoices."]},
    "CROSS_BORDER_ANOMALY": {"name": "a cross-border anomaly", "meaning": "Money goes abroad in a way that is new for this customer.",
        "innocent": "Family support, studies or a new foreign supplier.", "steps": ["Ask for the purpose of the transfer.", "Ask for a supporting document.", "Send to Compliance if the purpose is not clear."]},
    "OTHER": {"name": "unusual activity without one clear pattern", "meaning": "Some rules fired, but they do not form a known pattern. Product limit breaches are also here.",
        "innocent": "A product limit was crossed by an honest customer.", "steps": ["Check the product limit.", "Confirm the reason for the amount.", "Close the alert if the explanation is clear."]},
    "NONE": {"name": "normal activity", "meaning": "No alert was created.", "innocent": "Normal behaviour.", "steps": ["No action is needed from this evidence alone."]},
}

GOVERNANCE = [
    ("Control breach is not fraud", "Visa Direct and ATM deposit limits are product controls. A breach needs a review. It does not prove fraud."),
    ("Visa Direct limit and ATM deposit limit", "Visa Direct limits: USD 1,000 for one transaction, USD 2,500 in 24 hours, USD 5,000 in 7 days and USD 10,000 in 30 days. ATM deposit limits: USD 4,000 at a normal machine and USD 9,900 at a recycler. Going over a limit needs a review. It does not prove fraud."),
    ("Human decision", "The Copilot gives evidence and a recommendation. Only a human analyst can decide that a case is confirmed fraud."),
    ("High value is not fraud", "Corporate, Premium, Prestige and Infinite customers often make large payments. Amount alone is not fraud evidence."),
    ("Diaspora payments", "Cross-border activity is normal for Diaspora customers when it is between DRC and the country where they live."),
    ("Counter-evidence", "Always look for facts that weaken the suspicion: trusted device, known beneficiary, scheduled payment, complete approvals."),
    ("Synthetic data", "All customers, payments, rules and thresholds in this project are synthetic. They are not Rawbank's real data or policies."),
]
