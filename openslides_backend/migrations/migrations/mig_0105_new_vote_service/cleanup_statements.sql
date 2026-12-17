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

DROP VIEW "poll";
ALTER TABLE poll_t ALTER COLUMN config_id SET NOT NULL;
ALTER TABLE poll_t ALTER COLUMN visibility SET NOT NULL;
ALTER TABLE poll_t ALTER COLUMN state TYPE enum_poll_state USING state::enum_poll_state;
ALTER TABLE poll_t ALTER COLUMN state SET DEFAULT 'created';


CREATE VIEW "poll" AS SELECT *,
array(select po.id from poll_option_t po where po.poll_id = p.id ORDER BY po.id) as option_ids,
array(select pb.id from poll_ballot_t pb where pb.poll_id = p.id ORDER BY pb.id) as ballot_ids,
array(select pb.id from poll_ballot_user_t pb where pb.poll_id = p.id ORDER BY pb.id) as ballot_user_ids,
array(select n.group_id from nm_group_poll_ids_poll_t n where n.poll_id = p.id ORDER BY n.group_id) as entitled_group_ids,
array(select pe.id from poll_entitled_user_t pe where pe.poll_id = p.id ORDER BY pe.id) as entitled_user_ids,
array(select pt.id from projection_t pt where pt.content_object_id_poll_id = p.id ORDER BY pt.id) as projection_ids
FROM poll_t p;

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
DEFERRED;
