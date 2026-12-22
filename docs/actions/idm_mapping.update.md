## Payload
```js
{
    // Required
    id: Id;
    // Optional
    idm_field: string;
    os_field: string;
    default_value: string;
    allow_update: boolean;
    override_default: boolean;
}
```

## Action
Updates an idm_mapping.

## Permissions
The user needs OML `can_manage_organization`.