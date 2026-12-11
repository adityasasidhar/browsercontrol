// BrowserControl's Firefox extension: background event page (filled in by later tasks).
//
// Data collection declared in manifest.json (browser_specific_settings.gecko.
// data_collection_permissions), per Mozilla's taxonomy at
// https://extensionworkshop.com/documentation/develop/firefox-builtin-data-consent/ :
// - websiteContent: screenshots, text and HTML of the tabs the user shares go to the
//   BrowserControl server on this computer, which passes them to the user's AI agent.
// - browsingActivity: the URLs and titles of shared tabs go the same way.
// Nothing is sent anywhere else, and only tabs the user shares are read.
