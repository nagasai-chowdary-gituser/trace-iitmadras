UPDATE public.payments p SET amount = b.amount FROM public.payments_null_amount_repair_backup b WHERE p.payment_id = b.payment_id AND p.amount = b.restore_amount;
DROP TABLE public.payments_null_amount_repair_backup;
