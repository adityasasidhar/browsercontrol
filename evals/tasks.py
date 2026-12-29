"""MiniWoB++ tasks used by the comparison, grouped by the skill they need."""

SUITES: dict[str, dict[str, list[str]]] = {
    "smoke": {
        "click": ["click-button"],
        "form": ["login-user"],
        "visual": ["count-shape"],
    },
    # Our own pages (evals/pages): each needs a tool beyond clicking and typing.
    "tools": {
        "special tool": [
            "tools-console",
            "tools-cookie",
            "tools-dark",
            "tools-hover",
            "tools-request",
        ],
    },
    # Drawn at random (seed 20261229) from the task families not used in the suites here, without
    # the real-time ones, after BrowserControl had been tuned on "core". Don't tune on these.
    "heldout": {
        "click": ["click-menu-2", "tic-tac-toe"],
        "form": [
            "choose-list",
            "copy-paste",
            "enter-text-dynamic",
            "focus-text-2",
            "sign-agreement",
            "text-transform",
            "unicode-test",
            "use-spinner",
        ],
        "multi-step": ["multi-layouts", "multi-orderings"],
        "read": ["scroll-text"],
        "visual": ["count-sides", "use-colorwheel-2"],
        "pointer": [
            "bisect-angle",
            "circle-center",
            "drag-cube",
            "draw-circle",
            "resize-textarea",
        ],
    },
    "core": {
        "click": [
            "click-checkboxes",
            "click-collapsible-2",
            "click-dialog-2",
            "click-scroll-list",
            "click-tab-2-hard",
        ],
        "form": [
            "buy-ticket",
            "choose-date",
            "enter-date",
            "enter-time",
            "form-sequence-3",
            "login-user-popup",
            "use-autocomplete",
        ],
        "multi-step": [
            "daily-calendar",
            "email-inbox-forward-nl",
            "email-inbox-star-reply",
            "navigate-tree",
            "number-checkboxes",
            "order-food",
            "search-engine",
            "social-media-some",
        ],
        "read": ["find-word", "phone-book", "read-table-2"],
        "visual": [
            "click-color",
            "click-pie",
            "click-shape",
            "count-shape",
            "grid-coordinate",
            "visual-addition",
        ],
        "pointer": [
            "drag-box",
            "drag-items",
            "draw-line",
            "highlight-text",
            "use-slider-2",
        ],
    },
}

CATEGORY = {t: c for suite in SUITES.values() for c, tasks in suite.items() for t in tasks}


def suite_tasks(name: str) -> list[str]:
    return [task for tasks in SUITES[name].values() for task in tasks]
