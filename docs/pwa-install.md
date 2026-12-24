# Install Fuellytics

Select **Installer** in the map controls. When the browser offers a native
installation prompt, the button opens it directly. Otherwise it shows the
browser menu steps. The button is hidden in the installed app window.
See [MDN's browser support and installation guide](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).

On iPhone and iPad, the help points to Safari's **Partager**, then
**Sur l’écran d’accueil**. Use **Ouvrir comme app web** where offered.
The installed app can use the existing optional price notifications.
[WebKit on Home Screen web apps](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

The manifest keeps the existing app ID and adds shortcuts to favorites and
city prices. The app uses the existing root service worker registration at
`/price-notification-worker.js`, so changing the worker script does not
replace the push subscription. The only item stored in Cache Storage is
the public offline page. The map and price APIs use the network. A failed
public navigation shows the offline page with a retry button.

No schema or environment changes are required. The site needs HTTPS in
production. Local development on localhost or loopback also works.

Run the browser checks against the local app:

```powershell
node scripts/verify_pwa_ui.cjs http://127.0.0.1:8010
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/verify_station_reports_ui.py --real-push
```

Chromium reports no installability errors. The test exercises the install
button through its prompt callback, the mobile help at 320 px, the
installed-window state and the offline/reconnect flow. The iPhone screen
is emulated. The real push check receives an encrypted price notification
in a disposable Chrome profile using the updated worker.
