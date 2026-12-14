-- Pending trigger events may prevent cleanup statements from executing, causing the migration to fail.
-- If this happens, uncomment the statements below for the affected tables to force the corresponding
-- deferred constraints to be checked immediately.
-- The exact set of constraints to check depends on which column values are modified in data_manipulation.
-- Not all constraint groups necessarily have pending events or need to be executed at this stage.

SET CONSTRAINTS
    fk_poll_t_config_id_poll_config_approval_id_poll_config_f74c82e,
    fk_poll_t_config_id_poll_config_rating_approval_id_poll_6ff58a7,
    fk_poll_t_config_id_poll_config_rating_score_id_poll_conff3b6f0,
    fk_poll_t_config_id_poll_config_selection_id_poll_config65f401f,
    fk_poll_t_config_id_poll_config_stv_scottish_id_poll_con0ff7fb4,
    fk_poll_t_content_object_id_assignment_id_assignment_t_id,
    fk_poll_t_content_object_id_motion_id_motion_t_id,
    fk_poll_t_content_object_id_topic_id_topic_t_id,
    fk_poll_t_meeting_id_meeting_t_id,
    tr_ud_not_null_poll_config_approval_poll_id,
    tr_ud_not_null_poll_config_rating_approval_poll_id,
    tr_ud_not_null_poll_config_rating_score_poll_id,
    tr_ud_not_null_poll_config_selection_poll_id,
    tr_ud_not_null_poll_config_stv_scottish_poll_id
IMMEDIATE;

DROP VIEW "group";
DROP VIEW "poll";
ALTER TABLE poll_t ALTER COLUMN config_id SET NOT NULL;
ALTER TABLE poll_t ALTER COLUMN visibility SET NOT NULL;
ALTER TABLE group_t ALTER COLUMN permissions TYPE enum_group_permissions[] USING permissions::enum_group_permissions[];
ALTER TABLE poll_t ALTER COLUMN state TYPE enum_poll_state USING state::enum_poll_state;
ALTER TABLE poll_t ALTER COLUMN state SET DEFAULT 'created';


CREATE VIEW "group" AS SELECT *,
array(select n.meeting_user_id from nm_group_meeting_user_ids_meeting_user_t n where n.group_id = g.id ORDER BY n.meeting_user_id) as meeting_user_ids,
(select m.id from meeting_t m where m.default_group_id = g.id) as default_group_for_meeting_id,
(select m.id from meeting_t m where m.admin_group_id = g.id) as admin_group_for_meeting_id,
(select m.id from meeting_t m where m.anonymous_group_id = g.id) as anonymous_group_for_meeting_id,
array(select n.meeting_mediafile_id from nm_group_mmagi_meeting_mediafile_t n where n.group_id = g.id ORDER BY n.meeting_mediafile_id) as meeting_mediafile_access_group_ids,
array(select n.meeting_mediafile_id from nm_group_mmiagi_meeting_mediafile_t n where n.group_id = g.id ORDER BY n.meeting_mediafile_id) as meeting_mediafile_inherited_access_group_ids,
array(select n.motion_comment_section_id from nm_group_read_comment_section_ids_motion_comment_section_t n where n.group_id = g.id ORDER BY n.motion_comment_section_id) as read_comment_section_ids,
array(select n.motion_comment_section_id from nm_group_write_comment_section_ids_motion_comment_section_t n where n.group_id = g.id ORDER BY n.motion_comment_section_id) as write_comment_section_ids,
array(select n.chat_group_id from nm_chat_group_read_group_ids_group_t n where n.group_id = g.id ORDER BY n.chat_group_id) as read_chat_group_ids,
array(select n.chat_group_id from nm_chat_group_write_group_ids_group_t n where n.group_id = g.id ORDER BY n.chat_group_id) as write_chat_group_ids,
array(select n.poll_id from nm_group_poll_ids_poll_t n where n.group_id = g.id ORDER BY n.poll_id) as poll_ids,
array(select n.meeting_poll_setting_id from nm_group_uimpsi_meeting_poll_setting_t n where n.group_id = g.id ORDER BY n.meeting_poll_setting_id) as used_in_meeting_poll_setting_ids
FROM group_t g;

comment on column "group".meeting_mediafile_inherited_access_group_ids is 'Calculated field.';


CREATE VIEW "poll" AS SELECT *,
array(select po.id from poll_option_t po where po.poll_id = p.id ORDER BY po.id) as option_ids,
array(select pb.id from poll_ballot_t pb where pb.poll_id = p.id ORDER BY pb.id) as ballot_ids,
array(select pb.id from poll_ballot_user_t pb where pb.poll_id = p.id ORDER BY pb.id) as ballot_user_ids,
array(select n.group_id from nm_group_poll_ids_poll_t n where n.poll_id = p.id ORDER BY n.group_id) as entitled_group_ids,
array(select pe.id from poll_entitled_user_t pe where pe.poll_id = p.id ORDER BY pe.id) as entitled_user_ids,
array(select pt.id from projection_t pt where pt.content_object_id_poll_id = p.id ORDER BY pt.id) as projection_ids
FROM poll_t p;

