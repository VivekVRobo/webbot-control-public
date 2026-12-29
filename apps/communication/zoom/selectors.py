"""
Zoom Web Selectors Catalog
"""

ZOOM_SELECTORS = {
    "auth_indicators": [
        'a#btn_user_profile',
        'div.profile-pic',
        'a[href*="/profile"]',
        'button#btn-dropdown-user',
        'div.user-info',
    ],
    "login_screen_markers": [
        'a[href*="/signin"]',
        'input#email',
        'input#password',
        'button#btnSubmit',
    ],
    "schedule_button": [
        'a#btnScheduleMeeting',
        'a[href*="/meeting/schedule"]',
        'button:has-text("Schedule")',
    ],
    "meetings_list": [
        'div.meeting-item',
        'tr.meeting-record',
        'a[href*="/meeting/detail"]',
    ],
}
