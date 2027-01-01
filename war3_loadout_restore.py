"""Generate equipment from a saved layout; never reuse serialized handles."""

def plan_choices(host):
    """Distinguish identically named saved plans without binding their targets."""
    # Plans are data owned by this trainer/application, not live game objects.
    # A restarted game can have another PID; restore binds a fresh target.
    records=[r for per_target in getattr(host,'_extension_saved_loadouts',{}).values()
             for r in per_target.values()]
    choices={}
    for index,record in enumerate(records,1):
        name=record['name']
        if sum(r['name']==name for r in records)>1:
            code=int(record.get('unit_type_id',0)).to_bytes(4,'big').decode('ascii','replace')
            name=f'{name} [{code} #{index}]'
        if name in choices:raise ValueError('Saved plan display identities collide')
        choices[name]=record
    return choices


def _batch_native_candidates(host,candidates):
    """Resolve full identities once; identical unit codes are not identities."""
    from war3_adapter.session import GameSession,NativeHandle,UnitRef
    if not isinstance(getattr(host,'_game_session',None),GameSession):return None
    refs=host._capture_unit_refs_24268(tuple(candidate for candidate,_ in candidates))
    bindings=host._engine_instance_24268().bind_unit_refs(refs,strict_selection=True)
    if (len(bindings)!=len(refs) or len(refs)!=len(candidates) or
            any(type(native) is not NativeHandle or type(ref) is not UnitRef or ref!=expected
                for (native,ref),expected in zip(bindings,refs))):
        raise RuntimeError('批量套装目标的原生编号与完整单位身份不一致，未开始恢复')
    mapped={native.value:candidate for (candidate,_),(native,_ref) in zip(candidates,bindings)}
    if len(mapped)!=len(candidates):
        raise RuntimeError('批量套装的英雄目标身份不唯一，未开始恢复')
    return mapped


def run_loadout_batch(host, name, action, record=None, *, with_backpack=False):
    if with_backpack and action == 'save' and not name:
        used_names = {record['name'] for record in plan_choices(host).values()}
        index = 1
        while f'套装{index}' in used_names:
            index += 1
        name = f'套装{index}'
    if action == 'restore' and name:
        choice=plan_choices(host).get(name)
        if choice is not None:name=choice['name']
    initial = host.extension_snapshot_24268()
    last = initial
    done, skipped, failures, item_skips, failure_explanations, talents, failure_reports = [], [], [], [], [], [], []
    backpacks = []
    saved_backpack_count = 0
    saved_choice_record = None
    rows = tuple(initial.get('selection', {}).get('rows', ()))
    candidates = tuple(host._selected_candidates_snapshot(None)) if action != 'save' else ()
    if not rows:
        raise RuntimeError('No selected units')
    native_candidates=_batch_native_candidates(host,candidates) if action!='save' else None
    for row in rows:
        handle = int(row['handle'])
        try:
            if int(row.get('level', 0)) <= 0:
                skipped.append((handle, 'Not a hero'))
                continue
            candidate = None
            if action != 'save':
                matches = ([native_candidates[handle]] if handle in native_candidates else []) if native_candidates is not None else [
                    c for c, h in candidates if int(h) == handle]
                if not matches and native_candidates is None:
                    # The external fallback returns full object identities;
                    # bind only an unambiguous type across both snapshots.
                    same_type = [r for r in rows if int(r['rawcode']) == int(row['rawcode'])]
                    if len(same_type) == 1:
                        matches = [c for c, _ in candidates if int(c.unit_type_id) == int(row['rawcode'])]
                if len(matches) != 1:
                    raise RuntimeError('Hero native/full identity mapping is not unique; no restore was issued')
                candidate = matches[0]
            with host._bound_elephant_selection(candidate, handle):
                current = host.extension_snapshot_24268()
                row = next((row for row in current.get('selection', {}).get('rows', ())
                            if int(row['handle']) == int(handle)), {})
                if int(row.get('level', 0)) <= 0:
                    skipped.append((handle, 'Not a hero'))
                    continue
                if int(current['bag_size']) != 30:
                    skipped.append((handle, 'No extended inventory'))
                    continue
                if action == 'save':
                    host._extension_pending_loadout_name = name
                    if with_backpack:
                        last = host.save_extension_loadout_24268(with_backpack=True)
                        saved_backpack_count += last['loadout_saved_backpack_count']
                        saved_choice_record = host._extension_saved_loadouts[(int(host.pid), handle)][name]
                    else:
                        last = host.save_extension_loadout_24268()
                elif action == 'restore':
                    records = [record for per_target in getattr(host, '_extension_saved_loadouts', {}).values()
                               for record in per_target.values()
                               if int(record.get('unit_type_id', 0)) == int(row['rawcode'])
                               and (not name or record['name'] == name)]
                    if with_backpack and records:
                        records = [entry for entry in records if 'backpack' in entry]
                        if not records:
                            skipped.append((handle, 'No backpack saved for this hero'))
                            continue
                    if len(records) != 1:
                        skipped.append((handle, 'No unique matching saved hero'))
                        continue
                    host._extension_pending_restore_record = records[0]
                    host._extension_pending_restore_name = records[0]['name']
                    last = (host.restore_extension_loadout_24268(with_backpack=True) if with_backpack
                            else host.restore_extension_loadout_24268())
                else:
                    if record is None:
                        raise ValueError('A selected plan is required for apply')
                    host._extension_pending_restore_record = record
                    host._extension_pending_restore_name = record['name']
                    last = (host.restore_extension_loadout_24268(with_backpack=True) if with_backpack
                            else host.restore_extension_loadout_24268())
                from war3_services.loadout_talents import prepare_display_state
                prepare_display_state(host,last)
                item_skips.extend((handle,entry) for entry in last.get('loadout_item_skips',()))
                if last.get('loadout_talents') is not None:
                    talents.append((handle,last['loadout_talents']))
                if 'loadout_backpack' in last:
                    backpacks.append((handle, last['loadout_backpack']))
                done.append(handle)
        except Exception as exc:
            from war3_error_messages import describe_error
            failures.append((handle, str(exc)))
            failure_explanations.append(describe_error(exc))
            # Preserve each underlying wire report; an aggregate description
            # must not discard the requested target or the actual selection.
            from war3_error_messages import _chain
            report=next((entry.report for entry in _chain(exc)
                         if isinstance(getattr(entry,'report',None),dict)),{})
            failure_reports.append(dict(target_unit=handle,report=report))
    last['loadout_batch'] = {
        'saved' if action == 'save' else 'restored': tuple(done),
        'skipped': tuple(skipped), 'failures': tuple(failures), 'item_skips': tuple(item_skips),
        'failure_explanations': tuple(failure_explanations),
        'talents': tuple(talents),
        'failure_reports': tuple(failure_reports),
    }
    if with_backpack:
        last['loadout_batch']['backpacks'] = tuple(backpacks)
        if action == 'save':
            last['loadout_batch']['saved_backpack_count'] = saved_backpack_count
            last['loadout_batch']['saved_choice'] = next(
                (label for label, value in plan_choices(host).items() if value is saved_choice_record), '')
    return last


def regenerate_loadout(host, saved, before, slot_types):
    from war3_services.loadout_runtime import restore_scope
    with restore_scope(host, before['target_unit'], saved.get('name', '')) as runtime:
        result = _regenerate_loadout(host, saved, before, slot_types, runtime)
    if runtime.refresh_result is not None:
        result['loadout_effect_refresh'] = runtime.refresh_result
        if runtime.refresh_result.get('status') in ('failed', 'unavailable'):
            result['loadout_postcondition_warning'] = '装备位置已核对；属性刷新需要检查，已保留装备'
    if getattr(host, '_game_session', None) is not None:
        final = host.extension_snapshot_24268()
        for key, value in result.items():
            if key.startswith('loadout_'):
                final[key] = value
        if any(final[k] != result[k] for k in ('target_unit', 'bag', 'equipment', 'bag_size')):
            final['loadout_postcondition_warning'] = '套装已完成装备；随后库存发生变化，已保留物品，请刷新检查'
        return final
    return result


def _regenerate_loadout(host, saved, before, slot_types, runtime):
    target = int(before['target_unit'])
    layout = tuple(saved['equipment'])
    if len(layout) != len(slot_types):
        raise ValueError('Invalid saved equipment slot count')
    charges = tuple(saved.get('equipment_charges', (0,) * len(layout)))
    if len(charges) != len(layout) or any(not 0 <= int(v) <= 1_000_000_000 for v in charges):
        raise ValueError('Invalid saved item charges')
    old_layout = tuple((int(row['handle']), int(row['rawcode'])) for row in before['equipment'])
    reusable = tuple(bool(old_layout[i][0]) and old_layout[i][1] == int(row[1])
        and int(before['equipment'][i].get('charges', 0)) == int(charges[i])
        for i, row in enumerate(layout))
    needed = sum(bool(int(row[1])) and not reusable[i] for i, row in enumerate(layout))
    displaced = sum(bool(handle) and not reusable[i] for i, (handle, _) in enumerate(old_layout))
    free = int(before['bag_size']) - sum(bool(int(row['handle'])) for row in before['bag'])
    # Reserve staging and rollback capacity before creating anything. Old
    # equipment is preserved in the bag, including after a successful restore.
    if free < needed + displaced:
        raise RuntimeError('扩展背包空位不足以生成套装并保留原装备，未开始恢复')
    requires_any = bool(saved.get('requires_any_slot')) or any(
        int(row[1]) and (len(row) < 3 or int(row[2]) not in (slot_types[index], 9))
        for index, row in enumerate(layout)
    )
    key = (int(getattr(host, 'pid', 0)), target)
    # Detect a missing classic staging slot before generating any plan items.
    # Definition checks are reused only within this restore, never across maps.
    from war3_adapter.session import GameSession
    if needed and isinstance(getattr(host,'_game_session',None),GameSession):
        from war3_services.equipment_effects import preflight_creation, require_creation_capacity
        checked=set()
        for index,row in enumerate(layout):
            code=int(row[1])
            if not code or reusable[index] or code in checked:continue
            checked.add(code)
            definition=preflight_creation(host,code,target)
            if not definition.get('equipment_type') and not definition.get('skipped'):
                require_creation_capacity(host,code,target,definition)
                break
    # An identical layout needs neither placement nor slot changes. Revalidate
    # any-slot before actual generation, including when a saved flag is true.
    if needed:
        host.set_extension_equipment_any_slot_24268(True)
    runtime.record('any_slot_ready', enabled=bool(getattr(host, '_extension_any_slot_enabled', {}).get(key)),
        saved_requires_any=requires_any, item_count=needed, free_bag_slots=free)
    created = []
    desired = []
    item_skips = []
    # Empty slot records may retain a UI/cache quantity; they own no item.
    expected_charges = [int(value) if int(row[1]) else 0 for row, value in zip(layout, charges)]
    placement_started = False
    current = before

    def committed_snapshot(current, warning=''):
        if int(current['target_unit']) != target:
            return None
        actual = tuple((int(item['handle']), int(item['rawcode'])) for item in current['equipment'])
        if len(desired) != len(layout) or actual != tuple(desired):
            return None
        mismatches = tuple(dict(slot=slot, expected=expected_charges[slot], actual=int(item.get('charges', 0)))
                           for slot, item in enumerate(current['equipment'])
                           if actual[slot][0] and int(item.get('charges', 0)) != expected_charges[slot])
        current['loadout_item_skips'] = tuple(item_skips)
        current['loadout_charge_mismatches'] = mismatches
        current['loadout_placement_verified'] = True
        if warning:
            current['loadout_postcondition_warning'] = warning
        return current
    try:
        for slot, row in enumerate(layout):
            rawcode = int(row[1])
            if reusable[slot]:
                desired.append(old_layout[slot])
                runtime.record('slot_preserved', slot=slot, item_handle=old_layout[slot][0], rawcode=rawcode)
                continue
            # Preserve a protected old instance before generating a replacement,
            # rather than discovering the restriction after other slots moved.
            if old_layout[slot][0]:
                from war3_services.equipment_effects import preflight_creation, skipped_snapshot
                check=preflight_creation(host,old_layout[slot][1],target)
                if check.get('skipped'):
                    reason=skipped_snapshot(before,old_layout[slot][1])['operation_skipped']
                    item_skips.append(dict(slot=slot,**reason))
                    desired.append(old_layout[slot])
                    expected_charges[slot]=int(before['equipment'][slot].get('charges',0))
                    continue
            if not rawcode:
                desired.append((0, 0))
                continue
            prior = current
            prior_handles = {int(item['handle']) for area in ('bag', 'equipment') for item in prior[area]}
            after = host.add_extension_item_24268(rawcode)
            current = after
            if int(after['target_unit']) != target:
                raise RuntimeError('Loadout target changed during creation; no replay was issued')
            if after.get('operation_skipped'):
                item_skips.append(dict(slot=slot,**after['operation_skipped']))
                desired.append(old_layout[slot])
                expected_charges[slot]=int(before['equipment'][slot].get('charges',0))
                continue
            fresh = [item for item in after['bag'] if int(item['handle']) not in prior_handles
                     and int(item['rawcode']) == rawcode and int(item['handle'])]
            if len(fresh) != 1:
                raise RuntimeError('Generated loadout item identity is not unique')
            item = fresh[0]
            created.append((int(item['handle']), rawcode))
            current_type = int(item.get('equipment_type', int(row[2]) if len(row) > 2 else 0))
            if current_type not in (slot_types[slot], 9) and not getattr(host, '_extension_any_slot_enabled', {}).get(key):
                host.set_extension_equipment_any_slot_24268(True)
            if int(item.get('charges', 0)) != int(charges[slot]):
                current = host.set_extension_bag_charges_24268(int(item['slot']), int(charges[slot]))
            desired.append(created[-1])
            runtime.record('item_generated', slot=slot, item_handle=int(item['handle']), rawcode=rawcode,
                desired_charges=int(charges[slot]), observed_charges=int(item.get('charges', 0)),
                equipment_type=current_type)
        placement_started = True
        after = host._restore_extension_loadout_handles_24268(tuple(desired), target)
        committed = committed_snapshot(after)
        if committed is None:
            raise RuntimeError('Generated loadout slot readback differs')
        runtime.record('placement_verified', desired=desired, item_skips=item_skips,
            charge_mismatches=committed.get('loadout_charge_mismatches', ()))
        return committed
    except Exception as exc:
        from war3_error_messages import _chain,describe_error
        source_report=next((entry.report for entry in _chain(exc)
                            if isinstance(getattr(entry,'report',None),dict)),{})
        if source_report.get('operation')=='loadout_selection' or describe_error(exc).get('business_error')==222:
            # A target-selection rejection is not a failed item definition.
            # It cannot authorize rollback/removal against another selection.
            error=RuntimeError('恢复期间内部目标核对不一致，已停止该英雄并保留物品')
            error.report=dict(operation='loadout',loadout_interrupted=True,target_unit=target,
                generated=tuple(created),placement_started=placement_started,cleanup_issued=False,
                original_equipment=old_layout,underlying_report=source_report)
            runtime.record('target_mismatch_preserved',report=error.report)
            raise error from exc
        errors = []
        if placement_started:
            # Equip can finish before effect-refresh/readback reports an error.
            # A proven completed layout is retained even if quantities differ.
            try:
                current = host.extension_snapshot_24268()
                committed = committed_snapshot(current, str(exc))
                if committed is not None:
                    return committed
            except Exception as read_exc:
                raise RuntimeError(f'套装装备结果待确认，已保留物品，请刷新检查：{exc}; {read_exc}') from exc
            if int(current['target_unit']) == target:
                generated = set(created)
                placed = tuple((int(row['handle']), int(row['rawcode'])) for row in current['equipment']
                               if (int(row['handle']), int(row['rawcode'])) in generated)
                if placed:
                    error = RuntimeError(f'套装已部分装备，已保留已装备和背包中的物品，请刷新检查剩余槽位：{exc}')
                    error.report = dict(loadout_partial_placement=True, target_unit=target,
                                        placed=placed, generated=tuple(created), cleanup_issued=False)
                    raise error from exc
            if isinstance(exc, TimeoutError) or (getattr(exc, 'report', None) or {}).get('cleanup_uncertain', False):
                raise RuntimeError(f'套装操作结果待确认，已保留物品，请刷新检查：{exc}') from exc
        rollback_ok = False
        try:
            rolled_back = host._restore_extension_loadout_handles_24268(old_layout, target)
            rollback_ok = (int(rolled_back['target_unit']) == target and
                           tuple((int(r['handle']), int(r['rawcode'])) for r in rolled_back['equipment']) == old_layout)
            if not rollback_ok:
                errors.append('Original equipment rollback was not verified')
        except Exception as rollback_exc:
            errors.append(str(rollback_exc))
        # Remove only newly generated instances, and only when they are
        # uniquely back in the bag. Never remove uncertain/equipped instances.
        for handle, rawcode in reversed(created) if rollback_ok else ():
            try:
                current = host.extension_snapshot_24268()
                if int(current['target_unit']) != target:
                    raise RuntimeError('Cleanup target changed')
                bag = [row for row in current['bag'] if int(row['handle']) == handle and int(row['rawcode']) == rawcode]
                if len(bag) != 1 or any(int(row['handle']) == handle for row in current['equipment']):
                    raise RuntimeError('Generated instance cleanup is uncertain')
                host._engine_instance_24268().extension(action=8, target_unit=target,
                    item_rawcode=rawcode, item_handle=handle)
                final = host.extension_snapshot_24268()
                if any(int(row['handle']) == handle for area in ('bag', 'equipment') for row in final[area]):
                    raise RuntimeError('Generated instance remains after cleanup')
            except Exception as cleanup_exc:
                errors.append(str(cleanup_exc))
        suffix = '; rollback/cleanup incomplete: ' + '; '.join(errors) if errors else ''
        raise RuntimeError(f'Loadout regeneration failed: {exc}{suffix}') from exc
