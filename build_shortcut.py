"""Build the unsigned Apple Shortcut. Use Apple's shortcuts sign to sign it."""
import argparse
import plistlib
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4


parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--server", required=True, help="Private API origin, e.g. http://100.64.0.42:8765")
args = parser.parse_args()
origin = urlsplit(args.server)
if (origin.scheme not in {"http", "https"} or not origin.hostname or origin.username
        or origin.password or origin.path not in {"", "/"} or origin.query or origin.fragment):
    parser.error("--server must be an HTTP(S) origin without a path or credentials")
text_id = str(uuid4()).upper()
prefix = args.server.rstrip("/") + "/shortcut/#"
workflow = {
    "WFWorkflowName": "YouTube to Moises",
    "WFWorkflowClientVersion": "4018.0.4",
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowIcon": {
        "WFWorkflowIconGlyphNumber": 59477,
        "WFWorkflowIconStartColor": 4282601983,
    },
    "WFWorkflowTypes": ["ActionExtension"],
    "WFQuickActionSurfaces": [],
    "WFWorkflowHasShortcutInputVariables": True,
    "WFWorkflowInputContentItemClasses": ["WFURLContentItem", "WFStringContentItem"],
    "WFWorkflowOutputContentItemClasses": [],
    "WFWorkflowImportQuestions": [],
    "WFWorkflowActions": [
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.gettext",
            "WFWorkflowActionParameters": {
                "UUID": text_id,
                "WFTextActionText": {
                    "WFSerializationType": "WFTextTokenString",
                    "Value": {
                        "string": prefix + "\ufffc",
                        "attachmentsByRange": {
                            "{" + str(len(prefix.encode("utf-16-le")) // 2) + ", 1}": {"Type": "ExtensionInput"},
                        },
                    },
                },
            },
        },
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.openurl",
            "WFWorkflowActionParameters": {
                "UUID": str(uuid4()).upper(),
                "WFInput": {
                    "WFSerializationType": "WFTextTokenAttachment",
                    "Value": {"Type": "ActionOutput", "OutputName": "Text", "OutputUUID": text_id},
                },
            },
        },
    ],
}
with args.output.open("wb") as destination:
    plistlib.dump(workflow, destination, fmt=plistlib.FMT_BINARY)
