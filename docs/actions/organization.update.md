## Payload
```js
{
// Required
    id: Id;
    
// Optional
// Group A
    name: string;
    description: HTMLStrict;
    legal_notice: string;
    privacy_policy: string;
    login_text: string;
    theme_id: Id;
    default_language: string;
    time_zone: string;
    users_email_sender: string;
    users_email_replyto: string;
    users_email_subject: string;
    users_email_body: text;
    require_duplicate_from: boolean;
    disable_forward_with_attachments: boolean;
    restrict_editing_same_level_committee_admins: boolean;
    restrict_edit_forward_committees: boolean;
    idm_identity_key: string;
    idm_organization_management_key: string;
    idm_committee_management_key: string;
    saml_login_button_text: string;
    saml_attr_mapping: JSON;
    saml_metadata_idp: text;
    saml_metadata_sp: text;
    saml_private_key: text;
    
// Group B
    enable_electronic_voting: boolean;
    enable_chat: boolean;
    enable_anonymous: boolean;
    reset_password_verbose_errors: boolean;
    limit_of_meetings: int;
    limit_of_users: int:
    url: string;
    saml_enabled: boolean;
}
```

## Action
Updates the organization.
Checks if the theme_id is one of the theme_ids.
`time_zone` must be a valid IANA timezone string.

This is an example of the saml_attr_mapping, where you can see the mappable fields.
```json
{
   "email": "email",
   "title": "title",
   "gender": "gender",
   "pronoun": "pronoun",
   "saml_id": "username",
   "is_active": "is_active",
   "last_name": "lastName",
   "first_name": "firstName",
   "member_number": "member_number"
}
```

## Permissions
- Users with OML of `can_manage_organization` can modify group A
- Users with OML of `superadmin` can modify group B
