-- 인재관 9to10 v2 — 수파베이스 스키마
-- 기존 학습NAVI 수파베이스 프로젝트를 그대로 쓰되, 테이블 이름 앞에 study_ 를 붙여 섞이지 않게 한다.
-- Supabase 대시보드 > SQL Editor 에 이 파일 전체를 한 번 실행하면 된다(다시 실행해도 안전).
--
-- v1의 study_day_logs(과목별 채우기)는 v2에서 쓰지 않는다. 이미 만들어 둔 프로젝트라면
-- 그대로 두어도 되고(과거 기록 보존), 새 프로젝트라면 아래 테이블만 있으면 된다.
--
-- 명부에서 학생을 지울 때(원장님 화면 > 명부 관리 > 학생 개별 삭제) 앱은 이 스키마의
-- `on delete cascade`에 기대지 않고 **자식 표(차감·교재·플랜·세션·고정·설정)를 먼저 지운 뒤**
-- study_students 행을 지운다. 그래서 cascade가 없는 프로젝트에서도 같은 결과가 나오고,
-- SQLite(외래키 없음)와 동작이 같다. 아래 cascade는 그대로 두어도 된다(이중 안전장치).

create table if not exists study_students (
  id          text primary key,
  name        text not null,
  school      text,
  grade       text,
  class_no    text,
  phone4      text,                              -- 휴대폰 '뒤 4자리'만 저장한다(전체 번호 저장 안 함)
  schedule    jsonb not null default '{}'::jsonb,
  active      boolean not null default true,
  note        text,
  created_at  timestamptz not null default now()
);

-- 주별 plan(JSON): timetable(주간 교과시간·📌 고정) + slots(30분 플랜) + weekly(자기주도 학습 플랜)
--   weekly = {"status": "draft"|"confirmed", "confirmed_at": "…",
--             "cells": {"mon": {"09:00": {kind, subject, textbook, goal, qty, unit, memo}, …}, …},
--             "links": {"math|마플수능기출": "<교재 병 id>"}}      -- v3: 칸·칸을 새로 만들지 않는다(JSON만 확장)
--   → v3로 올려도 SQL을 다시 실행할 필요가 없습니다(기존 plan은 weekly가 없어도 빈 표로 열림).
create table if not exists study_week_plans (
  id          text primary key default replace(gen_random_uuid()::text, '-', ''),
  student_id  text not null references study_students(id) on delete cascade,
  week_start  date not null,                      -- 그 주 월요일
  plan        jsonb not null default '{}'::jsonb,
  updated_at  timestamptz not null default now(),
  unique (student_id, week_start)
);

-- 교재 병: 총 목표 분량(가득 찬 병) · 보류(paused_until) · 보관(archived) · 완독일(completed_at)
create table if not exists study_bottles (
  id           text primary key,
  student_id   text not null references study_students(id) on delete cascade,
  subject      text not null,                     -- korean/math/english/history/inquiry1/inquiry2
  textbook     text not null,
  unit         text not null default '문항',
  total        integer not null check (total > 0),
  created_at   timestamptz not null default now(),
  archived     boolean not null default false,
  paused_until date,
  completed_at date                               -- 잔량이 0이 된 날 → 🏆 완독 트로피(진행 중 목록에서 빠짐)
);

-- 차감 정산 기록(append-only): 마감에서 적은 만큼 쌓인다. 남은 양 = total - sum(amount)
create table if not exists study_bottle_logs (
  id          text primary key,
  student_id  text not null references study_students(id) on delete cascade,
  bottle_id   text not null references study_bottles(id) on delete cascade,
  date        date not null,
  amount      integer not null check (amount > 0),
  memo        text,
  created_at  timestamptz not null default now()
);

-- 하루 시작/마감과 지각: 기준 시각 대비 늦음(분) · 마감 1줄 메모(close_memo)
create table if not exists study_day_sessions (
  id              text primary key,
  student_id      text not null references study_students(id) on delete cascade,
  date            date not null,
  started_at      text,                           -- 'HH:MM'
  start_deadline  text,
  start_late      boolean not null default false,
  start_late_min  integer not null default 0,
  closed_at       text,
  close_deadline  text,
  close_late      boolean not null default false,
  close_late_min  integer not null default 0,
  close_pct       integer,
  close_memo      text,                           -- '오늘 막힌 부분 / 내일 바로 볼 1줄 메모'
  unique (student_id, date)
);

-- 학생별 📌 고정 일정(고정/해제를 한 곳에서 관리 — 해제가 모든 주에 전파된다)
create table if not exists study_fixed_schedules (
  student_id  text primary key references study_students(id) on delete cascade,
  fixed       jsonb,                              -- null이면 '고정 없음'
  updated_at  timestamptz not null default now()
);

-- 학생별 설정: 기준 시작/마감 시각, 미실행 판정 일수
create table if not exists study_settings (
  student_id  text primary key references study_students(id) on delete cascade,
  settings    jsonb not null default '{}'::jsonb,
  updated_at  timestamptz not null default now()
);

create index if not exists idx_study_plans_student on study_week_plans (student_id, week_start);
create index if not exists idx_study_bottles_student on study_bottles (student_id, archived);
create index if not exists idx_study_bottle_logs_student on study_bottle_logs (student_id, date);
create index if not exists idx_study_sessions_student on study_day_sessions (student_id, date);

-- v2.1(학습효율 3대 기능)으로 이미 만들어 둔 프로젝트에 새 칸을 더한다(다시 실행해도 안전).
alter table study_bottles add column if not exists completed_at date;
alter table study_day_sessions add column if not exists close_memo text;

-- 학생 접속은 앱 안에서 '이름 + 휴대폰 뒤 4자리'로 확인하고, 앱은 anon 키로 접속한다.
-- 학습NAVI와 같은 방식으로 RLS는 끈 상태(테이블 이름이 study_ 로 분리되어 있어 충돌 없음).
-- RLS를 켜고 싶다면 anon 키를 쓰는 앱 특성상 아래처럼 열어 두는 정책이 필요하다.
-- alter table study_students enable row level security;
-- alter table study_week_plans enable row level security;
-- alter table study_bottles enable row level security;
-- alter table study_bottle_logs enable row level security;
-- alter table study_day_sessions enable row level security;
-- alter table study_settings enable row level security;
-- create policy study_students_all on study_students for all using (true) with check (true);
-- create policy study_plans_all on study_week_plans for all using (true) with check (true);
-- create policy study_bottles_all on study_bottles for all using (true) with check (true);
-- create policy study_bottle_logs_all on study_bottle_logs for all using (true) with check (true);
-- create policy study_sessions_all on study_day_sessions for all using (true) with check (true);
-- create policy study_settings_all on study_settings for all using (true) with check (true);
