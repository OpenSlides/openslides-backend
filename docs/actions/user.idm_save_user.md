## Payload

```js
{
    saml_id: string; // required
    title: string;
    first_name: string;
    last_name: string;
    email: string;
    gender: string;
    pronoun: string;
    is_active: boolean;
    is_physical_person: boolean;
    member_number: string;
    // Additional meeting related data can be given. See below explanation on idm mappers.
}
```

## Action
The attributes for the payload are all configured in organization-wide settings. The configuration consists of a list of source attribute - target attribute pairs, where the target attributes are the ones documented in the payload.
Creates or updates the saml-account, depending whether the given `saml_id` exists or not. The `saml_id` is guaranteed to be unique in the whole system. If a gender does not exist in the collection, it will be created; an empty gender string removes the user's gender_id. The other fields will be set on creation or update.
The action must be `STACK_INTERNAL`. It should be called only from the auth service.

Extras to do on creation:

- As the field `username` is required, we copy the `saml_id` from payload to the `username` field, if the account will be created. Check and append the `username` with a current number to be unique.

- On creation the following fields will be set different from their default values:

    - `password`: do not fill
    - `default_password`: do not fill
    - `can_change_own_password`: `False`

    As you can see there is no password for local login and the user can't change it.

Meeting related user information can be set and updated via the idm mappers.
Idm being a shorthand for identity management.

### IDM Mappers
- Are essentially Committee Group Mappers, matching users to committees and their groups within meetings of that committee.
- Mappers match committees by the committees `identity_key` if the value behind the `idm_identity_key` in the idp sent data begins with it. The match is case-insensitive. If no data for the idm_identity_key is sent, the action fails with an error.

- Multiple mappers can match for a single committee.
- A mapper also only matches if every condition its list of `condition_ids` resolve to true.
    - If no condition is given this defaults to true.
    - IDP sent data (resolved by the key stored in `condition/idm_field`) is compared with the conditions regex (partial match if not specified with line start and end).
    - A value that matches partially but not completely (fullmatch) is only logged on debug, the mapper still matches.
    - List entries are compared individually so that it fulfills a list-contains-value logic.
    - If the data is not a string, then it will be cast to a string for this purpose. F.e. `"True"`, `"4"` and so on.
- Only meetings which are enabled for the identity management mapping via the flag `meeting/enable_idm_matching` are respected.
- Groups are matched by their exact external_id, stored in the matched mappers.
    - If no group of a meeting is matched, the user isn't added to that meeting or its meeting data updated.
    - If a default group is matched in a meeting, the user is only mapped to that group if it's not matched to another group within the same meeting.
- That means, users are only added to or updated in a meeting if its committee and at least one of its groups are matched while it is also enabled for idm.

- Meeting related user data will be mapped by the matched mappers `idm_mapping`s. Each representing one `meeting_user` attribute (number, comment, vote_weight, present, groups, structure_level_ids).
    - If `allow_update` is set to false, the mapping is only applied if the user does not already exist in the meeting. If it is not given it defaults to true.
    - A default value can be given in case the payloads attribute does not exist or contains no data. Exceptions: for number no default is applied, only the value sent by the IDP. If neither value nor default exists, this is logged on debug.
    - Structure levels are given as a list or a single comma-separated string of `structure_level` `name`s.
    - If a structure level does not exist, it is created.
    - Previously set groups and structure levels will not be unset.
    - Vote weights need to be given as maximum 6 fractional digits decimal strings or integers. Values are only applied if `override_default` is set to true on the mapping or the user has no default_vote_weight; otherwise this is logged on debug. Invalid values are logged as errors and the field is not set.
    - present is parsed as boolean (f.e. true/false, 1/0); invalid values are logged as errors and the field is not set. It updates is_present_in_meeting_ids.
- On conflict of multiple mappers mappings on a same meetings field the data of the mapper with the highest `idm_mapper/weight` is used (mappers are sorted ascending by weight, default 10000; the last one wins. On a tie the older `idm_mapper`.).
    - Structure levels data is combined over mappers.
    - Comments are concatenated with a single space over mappers.
- The value stored within `organization/idm_organization_management_key` resolves the idp sent data to which type of organization management level the user gets. Only CAN_MANAGE_ORGANIZATION and CAN_MANAGE_USERS are accepted (otherwise debug-log); the level is only raised, never lowered.
- The value stored within `organization/idm_committee_management_key` resolves the idp sent data to which committees user gets added as admin. (Exact match on `committee/identity_key`s, comma-separated strings or lists are accepted; existing committee memberships are kept.)
- This should only be used if you are sure that users aren't deleted from meetings without altering the idp or matching rules. Otherwise they would be readded with the next login if applicable. Participants can be locked out from the meeting, in preference to removing them from the meeting.

If you are using Keycloak as your SAML-server, make sure to fill the attributes of all users. Then you also need to configure for each attribute in 'Clients' a mapping for your Openslides services 'Client Scopes'. Choose 'User Attribute' and assign the 'User Attribute' as in the step before and the 'SAML Attribut Name' as defined in Openslides `idm_field` of `idm_condition` or `idm_mapping`.

## Return Value

The action always returns the `user_id` in the response object in `response.json["results"][0][0]['user_id']`

## Permissions
This action can be called only from inside the stack. This will be done from the auth service on login of a user for OpenSlides. There are no more permissions required.
