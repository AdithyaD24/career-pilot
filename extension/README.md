# CareerPilot browser extension

Save the job posting you're looking at to CareerPilot in one click (Chrome, Edge, Brave and
other Chromium browsers).

## Install

1. Open `chrome://extensions` (or `edge://extensions`) and turn on **Developer mode**.
2. Click **Load unpacked** and choose this `extension` folder.
3. The options page opens: enter your CareerPilot address, e.g. `http://localhost:3000`.
   (CareerPilot → Settings → *Save jobs from your browser* shows it with a Copy button.)

## Use

- On a job posting, click the CareerPilot button in the toolbar.
- Or right-click any link to a posting and choose **Save link to CareerPilot**.

CareerPilot opens in a new tab with the link already read: company, role, location, skills and
the job description are filled in. Check them and click **Save opportunity**.

## Privacy

The extension has no access to your CareerPilot account and keeps no data except the address
you entered. It opens `<your CareerPilot>/?add=<link of the page>`. The site does the rest with
the session you already have there. Permissions:

- `activeTab`: read the address of the current tab, only when you click the button.
- `contextMenus`: the right-click entries.
- `storage`: remember your CareerPilot address.

A bookmarklet that does the same works in any browser: see CareerPilot → Settings.
