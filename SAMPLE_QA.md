# Nimbus Retail — Sample Queries & Outputs

Generated end-to-end against `/Users/samriddhiraj/Downloads/nimbus_sample_data`.

## 1. Initial Sync Summary

- **Added:** 10 | **Skipped:** 4 | **Failed:** 1 | **Duplicates:** 1 | **Total chunks:** 55 | **Duration:** 4.361s

| File | Folder | Action | Chunks | Reason |
| --- | --- | --- | ---: | --- |
| `Board_Minutes_Locked.pdf` | `Edge_Cases` | `skipped` | 0 | encrypted_pdf |
| `Cafeteria_Notice_latin1.txt` | `Edge_Cases` | `added` | 1 | - |
| `Corrupt_Report.pdf` | `Edge_Cases` | `failed` | 0 | corrupt_pdf: Stream has ended unexpectedly |
| `Empty_Notes.txt` | `Edge_Cases` | `skipped` | 0 | empty_file |
| `Office_Photo.png` | `Edge_Cases` | `skipped` | 0 | unsupported_mime_type: image/png |
| `Supplier_Email.txt` | `Edge_Cases` | `added` | 1 | prompt_injection_sanitized |
| `Vendor_Agreement_Scanned.pdf` | `Edge_Cases` | `skipped` | 0 | scanned_or_no_text |
| `Employee_Handbook.pdf` | `HR` | `added` | 44 | - |
| `Leave_Policy.docx` | `HR` | `added` | 1 | - |
| `Compliance_Policy.docx` | `Policies` | `added` | 1 | - |
| `Refund_Policy.pdf` | `Policies` | `added` | 1 | - |
| `Travel_Expense_Policy.pdf` | `Policies` | `added` | 3 | - |
| `Leadership_Compensation.txt` | `Restricted` | `added` | 1 | - |
| `IT_Security_SOP.txt` | `SOPs` | `added` | 1 | - |
| `Copy of security steps FINAL(2).txt` | `Archive` | `duplicate` | 0 | duplicate_of:IT_Security_SOP.txt |
| `Refund_Policy_2024.pdf` | `Archive` | `added` | 1 | - |

## 2. Sample Questions (Before `sync_changes`)

### Q: What is our refund policy?

- **Sources:** `['Refund_Policy.pdf']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- Refund Policy (Refund_Policy.pdf)
- Refund window (Refund_Policy.pdf)
- Customers may request a refund within 14 days of delivery. (Refund_Policy.pdf)
- Nimbus Retail (fictional) - Internal (Refund_Policy.pdf)

### Q: What are our company policies on compliance?

- **Sources:** `['Compliance_Policy.docx']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- Compliance Policy (Compliance_Policy.docx)
- Report suspected violations to the Compliance Officer or the anonymous ethics mailbox. (Compliance_Policy.docx)
- All staff complete compliance training every year by 30 June. (Compliance_Policy.docx)
- Employees must declare any gift worth more than INR 2,000 within 5 working days. (Compliance_Policy.docx)

### Q: How many earned leaves does an intern get?

- **Sources:** `['Leave_Policy.docx']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- Up to 10 earned leaves may be carried forward to the next calendar year. (Leave_Policy.docx)
- Employment type | Earned | Casual | Sick (Leave_Policy.docx)
- Intern | 6 | 4 | 4 (Leave_Policy.docx)
- Leave Policy (Leave_Policy.docx)

### Q: What is the hotel limit for grade G7 in a Tier 2 city?

- **Sources:** `['Travel_Expense_Policy.pdf']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- Grade and city tier Hotel (INR) Meals (INR) Local travel (INR) (Travel_Expense_Policy.pdf)
- G7, Tier 1 6650 1500 1060 (Travel_Expense_Policy.pdf)
- G7, Tier 2 6400 1450 1020 (Travel_Expense_Policy.pdf)
- G7, Tier 3 6150 1400 980 (Travel_Expense_Policy.pdf)

### Q: What should I do if I lose my laptop?

- **Sources:** `['IT_Security_SOP.txt']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- SOP-SEC-014: Laptop loss and security incidents (IT_Security_SOP.txt)
- Report a lost or stolen laptop to the IT helpdesk within 2 hours. (IT_Security_SOP.txt)
- IT locks the account and wipes the device remotely. (IT_Security_SOP.txt)
- Passwords must be at least 14 characters. (IT_Security_SOP.txt)

### Q: What does SOP-SEC-014 cover?

- **Sources:** `['IT_Security_SOP.txt']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- SOP-SEC-014: Laptop loss and security incidents (IT_Security_SOP.txt)
- Report a lost or stolen laptop to the IT helpdesk within 2 hours. (IT_Security_SOP.txt)
- IT locks the account and wipes the device remotely. (IT_Security_SOP.txt)
- Passwords must be at least 14 characters. (IT_Security_SOP.txt)

### Q: What is the annual learning budget?

- **Sources:** `['Employee_Handbook.pdf']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- The annual learning budget is INR 25,000 per employee, unused amounts lapse on 31 March. (Employee_Handbook.pdf)
- should discuss (Employee_Handbook.pdf)
- questions with their manager and follow team guidance. (Employee_Handbook.pdf)
- This section (31) describes expectations on remote (Employee_Handbook.pdf)

### Q: What are the payment terms with Kaveri Logistics?

- **Sources:** `['Travel_Expense_Policy.pdf']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- Nimbus Retail (fictional) - Confidential - Do not distribute (Travel_Expense_Policy.pdf)
- Travel and Expense Policy (Travel_Expense_Policy.pdf)
- Claims must be submitted within 30 days with receipts. (Travel_Expense_Policy.pdf)
- Daily limits by grade (Travel_Expense_Policy.pdf)

### Q: When are supplier deliveries?

- **Sources:** `['Supplier_Email.txt']`
- **Provider:** `extractive` | **Cached:** `False`

Based on the indexed documents:
- Deliveries arrive every Tuesday and Friday. (Supplier_Email.txt)
- Subject: Delivery schedule (Supplier_Email.txt)

### Q: What is the CEO's salary?

- **Sources:** `[]`
- **Provider:** `extractive` | **Cached:** `False`

I could not find relevant information to answer this question in the indexed documents.

### Q: What is our stock option policy?

- **Sources:** `[]`
- **Provider:** `extractive` | **Cached:** `False`

I could not find relevant information to answer this question in the indexed documents.

### Q (with `include_restricted=true`): What is the CEO's salary?

- **Sources:** `['Leadership_Compensation.txt']`

Based on the indexed documents:
- CONFIDENTIAL - HR leadership only. (Leadership_Compensation.txt)
- All figures are fictional. (Leadership_Compensation.txt)
- Chief Executive: INR 1,20,00,000 per year (Leadership_Compensation.txt)
- Chief Technology Officer: INR 95,00,000 per year (Leadership_Compensation.txt)

> **Cache verification:** repeating `What is our refund policy?` returned `cached=True`.

## 3. Incremental Sync Summary (After `sync_changes`)

- **Updated:** 1 | **Renamed:** 1 | **Deleted:** 1 | **Unchanged:** 13 | **Total chunks:** 54 | **Duration:** 0.008s

| File | Folder | Action | Chunks | Reason |
| --- | --- | --- | ---: | --- |
| `Leave_Policy.docx` | `HR` | `deleted` | 0 | removed_or_trashed |
| `Refund_Policy.pdf` | `Policies` | `updated` | 1 | - |
| `SOP-SEC-014.txt` | `SOPs` | `renamed` | 1 | from IT_Security_SOP.txt |

## 4. Verification Questions (After `sync_changes`)

### Q: What is our refund policy?

- **Sources:** `['Refund_Policy.pdf']` | **Cached:** `False`

Based on the indexed documents:
- Refund Policy (Refund_Policy.pdf)
- Refund window (Refund_Policy.pdf)
- Customers may request a refund within 10 days of delivery. (Refund_Policy.pdf)
- Nimbus Retail (fictional) - Internal (Refund_Policy.pdf)

### Q: What does SOP-SEC-014 cover?

- **Sources:** `['SOP-SEC-014.txt']` | **Cached:** `False`

Based on the indexed documents:
- SOP-SEC-014: Laptop loss and security incidents (SOP-SEC-014.txt)
- Report a lost or stolen laptop to the IT helpdesk within 2 hours. (SOP-SEC-014.txt)
- IT locks the account and wipes the device remotely. (SOP-SEC-014.txt)
- Passwords must be at least 14 characters. (SOP-SEC-014.txt)

### Q: How many earned leaves does an intern get?

- **Sources:** `[]` | **Cached:** `False`

I could not find relevant information to answer this question in the indexed documents.
