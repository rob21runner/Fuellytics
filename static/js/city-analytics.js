(function () {
    'use strict';
    const city = document.body.dataset.city;
    if (location.hash === '#recherche' && city) {
        history.replaceState(history.state, '', location.pathname + location.search);
        trackEvent('citySearch', {city});
    }
    trackPageView('city');
})();
