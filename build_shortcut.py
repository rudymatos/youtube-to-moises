"""Build the unsigned Apple Shortcut. Use Apple's shortcuts sign to sign it."""
import argparse
import plistlib
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4


parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--server", help="Prefill the API origin and skip the import question")
args = parser.parse_args()
if args.server:
    origin = urlsplit(args.server)
    if (origin.scheme not in {"http", "https"} or not origin.hostname or origin.username
            or origin.password or origin.path not in {"", "/"} or origin.query or origin.fragment):
        parser.error("--server must be an HTTP(S) origin without a path or credentials")

server_id = str(uuid4()).upper()
text_id = str(uuid4()).upper()
separator = "/shortcut/#"
server_value = args.server.rstrip("/") if args.server else ""
questions = [] if args.server else [{
    "ActionIndex": 0,
    "Category": "Parameter",
    "ParameterKey": "WFTextActionText",
    "DefaultValue": "",
    "Text": "Enter your server URL, including http:// or https:// and any port. Omit the trailing slash and /shortcut/.",
}]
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
    "WFWorkflowImportQuestions": questions,
    "WFWorkflowActions": [
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.gettext",
            "WFWorkflowActionParameters": {
                "UUID": server_id,
                "WFTextActionText": server_value,
            },
        },
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.gettext",
            "WFWorkflowActionParameters": {
                "UUID": text_id,
                "WFTextActionText": {
                    "WFSerializationType": "WFTextTokenString",
                    "Value": {
                        "string": "\ufffc" + separator + "\ufffc",
                        "attachmentsByRange": {
                            "{0, 1}": {
                                "Type": "ActionOutput", "OutputName": "Text", "OutputUUID": server_id,
                            },
                            "{" + str(len(separator) + 1) + ", 1}": {"Type": "ExtensionInput"},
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
