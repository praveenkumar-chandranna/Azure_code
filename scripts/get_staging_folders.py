"""
get_staging_folders.py
Reads the generated package.xml and prints the absolute paths of
force-app/main/default sub-folders that contain the packaged types.
One path per line — consumed by the pipeline to build --source-dir args.

Required env vars:
  PACKAGE_PATH   - absolute path to the generated package.xml
  BUILD_SOURCES  - $(Build.SourcesDirectory)
"""
import xml.etree.ElementTree as ET
import os

tree = ET.parse(os.environ["PACKAGE_PATH"])
ns = {"sf": "http://soap.sforce.com/2006/04/metadata"}
names = {t.text for t in tree.findall(".//sf:name", ns) if t.text}

TYPE_TO_FOLDER = {
    "ApexClass": "classes", "ApexTrigger": "triggers", "ApexPage": "pages",
    "ApexComponent": "components", "LightningComponentBundle": "lwc",
    "AuraDefinitionBundle": "aura", "FlexiPage": "flexipages",
    "StaticResource": "staticresources", "ContentAsset": "contentassets",
    "CustomObject": "objects", "CustomField": "objects", "ValidationRule": "objects",
    "RecordType": "objects", "ListView": "objects", "CompactLayout": "objects",
    "FieldSet": "objects", "BusinessProcess": "objects", "WebLink": "objects",
    "Index": "objects", "SharingReason": "objects",
    "Layout": "layouts", "QuickAction": "quickActions", "Flow": "flows",
    "Workflow": "workflows", "CustomMetadata": "customMetadata",
    "PermissionSet": "permissionsets", "PermissionSetGroup": "permissionsetgroups",
    "Profile": "profiles", "MutingPermissionSet": "mutingpermissionsets",
    "CustomLabels": "labels", "CustomLabel": "labels",
    "Translations": "translations", "CustomObjectTranslation": "objectTranslations",
    "GlobalValueSetTranslation": "globalValueSetTranslations",
    "StandardValueSetTranslation": "standardValueSetTranslations",
    "GlobalValueSet": "globalValueSets", "StandardValueSet": "standardValueSets",
    "Report": "reports", "Dashboard": "dashboards",
    "ReportFolder": "reports", "DashboardFolder": "dashboards",
    "EmailTemplate": "email", "Document": "documents",
    "ExperienceBundle": "experiences", "Network": "networks",
    "NavigationMenu": "navigationMenus", "CustomSite": "sites",
    "Settings": "settings", "RemoteSiteSetting": "remoteSiteSettings",
    "CspTrustedSite": "cspTrustedSites", "NamedCredential": "namedCredentials",
    "ExternalCredential": "externalCredentials", "ConnectedApp": "connectedApps",
    "DuplicateRule": "duplicateRules", "MatchingRule": "matchingRules",
    "AssignmentRules": "assignmentRules", "AutoResponseRules": "autoResponseRules",
    "EscalationRules": "escalationRules", "ApprovalProcess": "approvalProcesses",
    "SharingRules": "sharingRules", "SharingSet": "sharingSets",
    "CustomTab": "tabs", "CustomApplication": "applications",
    "CustomPermission": "customPermissions",
    "CustomNotificationType": "notificationtypes",
    "ServiceChannel": "serviceChannels", "Queue": "queues",
    "Role": "roles", "Group": "groups",
    "MilestoneType": "milestoneTypes", "EntitlementProcess": "entitlementProcesses",
    "ApexEmailNotifications": "apexEmailNotifications",
    "PathAssistant": "pathAssistants", "UserAccessPolicy": "useraccesspolicies",
    "FieldRestrictionRule": "fieldRestrictionRules",
    "RestrictionRule": "fieldRestrictionRules",
    "ActionPlanTemplate": "actionPlanTemplates",
    "ActionableListDefinition": "actionableListDefinitions",
    "AppMenu": "appMenus", "Certificate": "certs",
    "EmailServicesFunction": "emailservices",
    "ExternalClientApplication": "externalClientApps",
    "ExtlClntAppGlobalOauthSettings": "extlClntAppGlobalOauthSets",
    "ExtlClntAppOauthConfigurablePolicies": "extlClntAppOauthPolicies",
    "ExtlClntAppOauthSettings": "extlClntAppOauthSettings",
    "ExtlClntAppConfigurablePolicies": "extlClntAppPolicies",
    "IframeWhiteListUrlSettings": "iframeWhiteListUrlSettings",
    "InboundCertificate": "inboundCertificates",
    "ProfilePasswordPolicy": "profilePasswordPolicies",
    "ProfileSessionSetting": "profileSessionSettings",
    "RecordActionDeployment": "recordActionDeployments",
    "SalesAgreementSettings": "salesAgreementSettings",
    "TimelineObjectDefinition": "timelineObjectDefinitions",
    "CampaignInfluenceModel": "campaignInfluenceModels",
    "ApplicationSubtypeDefinition": "ApplicationSubtypeDefinitions",
    "BusinessProcessTypeDefinition": "BusinessProcessTypeDefinitions",
    "ExplainabilityActionDefinition": "ExplainabilityActionDefinitions",
    "ExplainabilityActionVersion": "ExplainabilityActionVersions",
    "PlatformEventSubscriberConfig": "PlatformEventSubscriberConfigs",
    "DataCategoryGroup": "datacategorygroups",
    "SamlSsoConfig": "samlssoconfigs",
    "TopicsForObjects": "topicsForObjects",
    "QueueRoutingConfig": "queueRoutingConfigs",
    "PresenceUserConfig": "presenceUserConfigs",
    "ServicePresenceStatus": "servicePresenceStatuses",
    "InstalledPackage": "installedPackages",
    "ManagedContentType": "managedContentTypes",
    "NotificationTypeConfig": "notificationTypeConfig",
    "NetworkBranding": "networkBranding",
    "Community": "communities", "Audience": "audience",
    "ReportType": "reportTypes",
}

base = os.path.join(os.environ["BUILD_SOURCES"], "force-app", "main", "default")
folders = {TYPE_TO_FOLDER[n] for n in names if n in TYPE_TO_FOLDER}
for folder in sorted(folders):
    path = os.path.join(base, folder)
    if os.path.isdir(path):
        print(path)
