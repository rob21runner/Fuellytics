/* Aggregate browser-day measurement, no payload, no visitor identifier. */
(() => {
    'use strict';
    if (window.FuelPrivacy && !window.FuelPrivacy.basic()) return;
    if (navigator.globalPrivacyControl === true || navigator.doNotTrack === '1') return;
    const count = () => fetch('/privacy/daily-audience', {method:'POST', credentials:'same-origin', cache:'no-store'}).catch(()=>{});
    const measure = () => {
        if (document.visibilityState !== 'visible') return;
        document.removeEventListener('visibilitychange', measure);
        if (navigator.locks?.request) navigator.locks.request('fuellytics-audience-day', count).catch(()=>{});
        else count();
    };
    document.addEventListener('visibilitychange',measure);
    measure();
})();
