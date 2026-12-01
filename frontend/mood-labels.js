// Friendly display names only. Keep API values, saved reports and chart grouping intact.
function formatMoodLabel(value) {
    const text=String(value ?? '');
    return text.trim()==='中立'||text.trim().toLowerCase()==='neutral'?'平常':text;
}

// Use for generated mood summaries, never for user messages or chat transcripts.
function formatMoodSummary(value) {
    return String(value ?? '').replace(/中立|\bneutral\b/gi,'平常');
}
