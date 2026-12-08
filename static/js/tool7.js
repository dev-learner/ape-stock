// static/js/tool7.js
window.Tool7 = {
    async show() {
        const container = document.getElementById("results");
        if (!container) return;

        container.innerHTML = `
            <div style="padding:16px;">
                <h2 style="margin-top:0;">Watchlists</h2>
                <p style="color:#94a3b8;">Local and eToro watchlist sync coming soon.</p>
            </div>
        `;
    },

    async refreshPrices() {
        // Placeholder until watchlist items are wired
    }
};