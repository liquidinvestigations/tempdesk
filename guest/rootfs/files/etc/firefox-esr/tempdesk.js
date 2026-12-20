// tempdesk: Firefox ESR tuned for a small desktop VM. Debian loads every /etc/firefox-esr/*.js.
pref("dom.ipc.processCount", 2);
pref("dom.ipc.processCount.webIsolated", 1);
pref("fission.autostart", false);              // fewer content processes; sites share them
pref("dom.ipc.processPrelaunch.enabled", false);
pref("browser.tabs.remote.separatePrivilegedContentProcess", false);
pref("browser.tabs.unloadOnLowMemory", true);
pref("browser.sessionstore.resume_from_crash", false);
pref("browser.sessionstore.max_tabs_undo", 0);
pref("browser.sessionstore.max_windows_undo", 0);
pref("browser.sessionstore.interval", 600000);
pref("browser.cache.disk.enable", false);
pref("browser.cache.memory.capacity", 32768);
pref("network.prefetch-next", false);
pref("network.dns.disablePrefetch", true);
pref("network.predictor.enabled", false);
pref("browser.urlbar.speculativeConnect.enabled", false);
pref("browser.startup.page", 0);
pref("browser.startup.homepage", "about:blank");
pref("browser.newtabpage.enabled", false);
pref("browser.aboutwelcome.enabled", false);
pref("browser.shell.checkDefaultBrowser", false);
pref("extensions.pocket.enabled", false);
pref("browser.ml.enable", false);
pref("datareporting.healthreport.uploadEnabled", false);
pref("datareporting.policy.dataSubmissionEnabled", false);
pref("toolkit.telemetry.enabled", false);
pref("app.normandy.enabled", false);
pref("gfx.webrender.software", true);
pref("layers.acceleration.disabled", true);
pref("media.hardware-video-decoding.enabled", false);
// No background connections: a desk talks to the network only when someone uses it.
pref("toolkit.telemetry.unified", false);
pref("toolkit.telemetry.archive.enabled", false);
pref("toolkit.telemetry.server", "");
pref("toolkit.coverage.endpoint.base", "");
pref("browser.ping-centre.telemetry", false);
pref("browser.newtabpage.activity-stream.feeds.telemetry", false);
pref("browser.newtabpage.activity-stream.telemetry", false);
pref("app.shield.optoutstudies.enabled", false);
pref("messaging-system.rsexperimentloader.enabled", false);
pref("browser.discovery.enabled", false);
pref("network.captive-portal-service.enabled", false);   // captive-portal pings (detectportal.firefox.com)
pref("network.connectivity-service.enabled", false);     // connectivity checks
pref("network.trr.mode", 5);                             // no DNS-over-HTTPS rollout
pref("dom.push.enabled", false);                         // no push-service WebSocket
pref("browser.safebrowsing.malware.enabled", false);     // no Safe Browsing list updates or lookups
pref("browser.safebrowsing.phishing.enabled", false);
pref("browser.safebrowsing.blockedURIs.enabled", false);
pref("browser.safebrowsing.downloads.enabled", false);
pref("browser.safebrowsing.downloads.remote.enabled", false);
pref("browser.safebrowsing.provider.google4.updateURL", "");
pref("browser.safebrowsing.provider.google.updateURL", "");
pref("browser.safebrowsing.provider.mozilla.updateURL", "");
pref("media.gmp-manager.updateEnabled", false);          // no OpenH264/Widevine plugin downloads
pref("media.gmp-gmpopenh264.enabled", false);
pref("media.gmp-widevinecdm.enabled", false);
pref("media.eme.enabled", false);
pref("extensions.getAddons.cache.enabled", false);
pref("extensions.systemAddon.update.enabled", false);
pref("extensions.update.enabled", false);
pref("browser.search.update", false);
pref("browser.region.network.url", "");
pref("browser.region.update.enabled", false);
pref("browser.topsites.contile.enabled", false);
pref("browser.newtabpage.activity-stream.feeds.topsites", false);
pref("browser.newtabpage.activity-stream.feeds.section.topstories", false);
pref("browser.newtabpage.activity-stream.showSponsored", false);
pref("browser.newtabpage.activity-stream.showSponsoredTopSites", false);
pref("browser.urlbar.suggest.quicksuggest.nonsponsored", false);
pref("browser.urlbar.suggest.quicksuggest.sponsored", false);
pref("browser.search.suggest.enabled", false);
pref("identity.fxaccounts.enabled", false);
pref("services.sync.engine.prefs", false);
pref("security.remote_settings.crlite_filters.enabled", false);
pref("security.remote_settings.intermediates.enabled", false);
pref("browser.contentblocking.report.lockwise.enabled", false);
pref("network.http.speculative-parallel-limit", 0);
// Remote Settings: no timer polls. The sync at start is stopped by /etc/tempdesk/hosts.block (its hosts); Firefox
// keeps the collections synced into its profile at image build and its bundled dumps.
pref("services.settings.poll_interval", 315360000);
// WebRTC: no local or VPN addresses in ICE candidates, only the default route's (the agent browser's profile has the same
// policy). A private desk has no UDP at all (Tor), so this matters on normal desks.
pref("media.peerconnection.ice.default_address_only", true);
pref("media.peerconnection.ice.no_host", true);
pref("media.peerconnection.ice.proxy_only_if_behind_proxy", true);
// .onion addresses: a private desk's Tor resolves them (transparent proxy, like Brave's), so Firefox must not refuse them.
pref("network.dns.blockDotOnion", false);
// Local Network Access: Firefox 153 - fix Cloudflare challenge over Tor.
pref("network.lna.skip-domains", "*.cloudflare.com");
