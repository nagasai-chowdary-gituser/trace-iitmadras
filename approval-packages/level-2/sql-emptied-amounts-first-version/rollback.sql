UPDATE public.payments p SET amount = b.amount FROM public.payments_20261229_null_repair_backup b WHERE p.payment_id = b.payment_id AND p.amount = b.recovery_order_amount;
DROP TABLE public.payments_20261229_null_repair_backup;
REVOKE SELECT ON public.payments FROM data_engineer;
ALTER TABLE public.payments OWNER TO data_engineer;
