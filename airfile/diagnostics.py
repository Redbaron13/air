"""Operator-facing remedies paired with retained technical errors."""
def remedy(stage):
    return {
        "render":"Verify the original in Repository, then check ffprobe can read its video or image stream. Install FFmpeg with the requested codec and retry.",
        "frames":"Check the master duration and timestamps with ffprobe. Use a shorter working segment if it exceeds the one-hour frame budget.",
        "deliver":"Open the selected rendition again. Confirm its current digest and client policy. Create a new approval for a changed selection.",
        "archive":"Compare source and sealed batch inventories. Resolve held files and verify the mounted original store before retrying.",
        "protect":"Mount the registered target. Check target UUID, tier, free space and permission to create files, then retry.",
        "restore":"Verify target UUID and protected SHA-256. Restore to new scratch. Use a different verified generation if bytes differ.",
    }.get(stage,"Inspect the affected receipt and event log. Correct its input or configuration before retrying.")
