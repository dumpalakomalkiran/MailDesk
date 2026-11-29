# MailDesk for Windows

MailDesk reviews two personal Gmail inboxes on your laptop. The browser is the review interface. The background Python process handles scheduling and talks directly to Gmail and the local Ollama service.

## Open the sample inbox

Extract the entire ZIP to a permanent folder. Double-click **Try sample inbox.cmd**. Python 3.11 or later must be on PATH (the build machine has Python 3.15). There are no pip dependencies. Sample replies and approvals stay in the sample database. Open the recruiter email, edit the reply, switch to Reply all to check the addresses, and try Approve & send. Sample mode simulates delivery.

## Enable live drafting

1. Run **Install model.cmd**. This uses Windows Package Manager to install Ollama if necessary and downloads qwen2.5:3b (about 1.9 GB). If winget is unavailable, install Ollama from https://ollama.com/download/windows then rerun the command. Start Ollama if the local service is offline.
2. Run **Benchmark model.cmd** to generate two synthetic drafts, including a recruiter request with missing details. Inspect quality, token counts and elapsed times on this laptop.
3. In https://console.cloud.google.com/ create or select your own project. Under APIs & Services, enable Gmail API. Under Google Auth Platform, configure branding, choose External audience and add both Gmail addresses as test users. In Data Access add gmail.readonly and gmail.send. Under Clients create an OAuth client of type Desktop app and download its JSON. Google may require reconnection after seven days for external apps in Testing with Gmail scopes.
4. Double-click **Start MailDesk.cmd**, open **Accounts & setup**, import the JSON and click **Connect a Gmail account**. Complete Google consent in your browser. Repeat for the second address. Keep credentials on this laptop.
5. Run **Enable sign-in startup.cmd** from the permanent folder. Windows will launch the live background server at your next sign-in. To disable this, remove MailDesk.lnk from the Windows Startup folder (open shell:startup). The dashboard is http://127.0.0.1:8765 and the sample dashboard uses port 8766. Closing the browser leaves the worker running.

## Inbox and delivery

Scheduled checks run during 08:00–22:00 IST. The first scan includes the past seven days of unread inbox mail. Gmail history checkpoints and a unique account/message key keep repeat scans from generating another draft for the same message. After a long offline gap a reconciliation checks unread mail against the same key. Checking and triage leave Gmail read status alone. Check now requests a scan outside the normal schedule too. Reload the queue for the latest results.

The worker examines one message at a time, excludes Gmail promotions, and asks the local model to classify other eligible messages. For context it includes up to two earlier messages. Email text and draft records are stored in the current user's local profile under %LOCALAPPDATA%\MailDesk. Windows DPAPI protects refresh tokens. Mail and drafts are stored in a regular SQLite database. Attachments from received mail are listed by name. Outgoing attachments (10 MB total) are chosen when sending. Save text and Reply all preserve edits; attachment selections must be made after these actions.

The review page displays the outgoing addresses. Fill in any missing information and use Approve & send for the version you reviewed. Stale drafts retain edits but require review of the updated thread. Check Gmail Sent for any item marked verify. An uncertain send is never retried automatically. Dismiss old items after reviewing them. Snoozed items return after an hour. An action-only item may be dismissed or answered manually. Optional startup requires the laptop awake and the user signed in. Internet access is needed for Gmail; inference runs on localhost.

## Verification

Run python -m unittest discover -s . -v from this folder. The tests use mock Gmail and synthetic messages. No test sends an email. Google consent and a local Ollama installation are needed for live verification.

