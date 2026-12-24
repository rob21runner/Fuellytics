(function () {
    'use strict';
    const display = window.matchMedia('(display-mode: standalone)');
    let registration, installPrompt, installed = false;

    function worker() {
        if (!window.isSecureContext || !('serviceWorker' in navigator)) return Promise.resolve(null);
        if (!registration) {
            registration = navigator.serviceWorker.register('/price-notification-worker.js').catch(error => {
                registration = null;
                throw error;
            });
        }
        return registration;
    }

    window.FuelPWA = {worker};
    function installedHere() {
        return installed || display.matches || navigator.standalone === true;
    }

    function updateInstallLink() {
        const link = document.getElementById('installFuellytics');
        if (link) link.hidden = installedHere();
    }

    window.addEventListener('beforeinstallprompt', event => {
        if (installedHere()) return;
        event.preventDefault();
        installPrompt = event;
    });
    window.addEventListener('appinstalled', () => {
        installed = true;
        installPrompt = null;
        updateInstallLink();
    });

    function isAppleMobile() {
        return /iPhone|iPad|iPod/.test(navigator.userAgent) ||
            (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    }

    function showInstructions(dialog) {
        const instructions = document.getElementById('installSteps');
        instructions.textContent = isAppleMobile()
            ? 'Dans Safari, touchez Partager, puis Sur l’écran d’accueil. Activez Ouvrir comme app web si cette option est proposée.'
            : 'Dans le menu du navigateur, choisissez Installer l’application ou Ajouter à l’écran d’accueil.';
        dialog.showModal();
    }

    function bind() {
        worker().catch(() => {});
        const link = document.getElementById('installFuellytics');
        const dialog = document.getElementById('installDialog');
        if (!link || !dialog?.showModal) return;
        updateInstallLink();
        display.addEventListener?.('change', updateInstallLink);
        dialog.querySelector('button').addEventListener('click', () => dialog.close());
        dialog.addEventListener('keydown', event => { if (event.key === 'Escape') event.stopPropagation(); });
        link.addEventListener('click', async event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            if (installedHere()) return;
            if (!installPrompt) {
                showInstructions(dialog);
                return;
            }
            const prompt = installPrompt;
            installPrompt = null;
            try {
                const choice = await prompt.prompt() || await prompt.userChoice;
                if (choice?.outcome === 'accepted') {
                    installed = true;
                    updateInstallLink();
                }
            } catch {
                if (!installedHere()) showInstructions(dialog);
            }
        });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind, {once:true});
    else bind();
})();
