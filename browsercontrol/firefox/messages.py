"""What BrowserControl tells the agent about Firefox, word for word."""

WAITING_FOR_TAB = (
    "No Firefox tab is shared yet. In Firefox, click the BrowserControl button on the "
    "tab the agent should use, then choose Share this tab."
)
PAIRING_INSTRUCTIONS = (
    "Pairing code: {code} (valid 2 minutes). In Firefox, click the BrowserControl "
    "button, enter the code, then choose Share this tab on the tab the agent should use."
)
REFUSED_TOOL = (
    "{tool} is not available while attached to Firefox. Available there: {available}. "
    "Use connect(disconnect=True) to go back to BrowserControl's own browser."
)
RESTRICTED_PAGE = (
    "BrowserControl can't see this page in Firefox ({url}). Firefox keeps extensions out "
    "of about: pages, addons.mozilla.org, the PDF viewer, reader view and view-source."
)
NO_REACTION = (
    "Note: the page did not visibly react. In Firefox, BrowserControl can only send "
    "simulated input, which some sites ignore."
)
KEY_NOT_EMULATED = (
    "Note: '{key}' was sent to the page, but in Firefox BrowserControl cannot run the "
    "browser's own action for that key."
)
DIALOG_TIMEOUT = (
    "Firefox did not answer within {seconds}s. The tab may be showing a dialog (alert, "
    "confirm, or a permission prompt); ask the user to check it."
)
DISCONNECTED = (
    "Firefox disconnected (the browser closed, or the extension was reloaded or disabled). "
    "Share a tab again to continue."
)
PORT_IN_USE = (
    "Port {port} is in use, probably by another BrowserControl attached to Firefox. Close "
    "that one, or set BROWSER_FIREFOX_PORT to another port here and in the extension's settings."
)
FULL_PAGE_UNAVAILABLE = "full_page screenshots are not available while attached to Firefox."
ARIA_UNAVAILABLE = 'get_page_content(format="aria") is not available while attached to Firefox.'
BATCH_TAB_CHANGED = (
    "The tab this act call started in is no longer the agent's tab (it stopped being "
    "shared, or the user shared another tab), so the step was not run."
)
STEP_UNAVAILABLE = (
    "'{action}' steps are not available while attached to Firefox. Steps that work there: "
    "{available}."
)
