/** Explicit deterministic UI scenario; not a fitted model or historical prediction. */
export function simulateAssumptions(a){
 const {laps_remaining:n,old_age:age,old_slope:old,new_slope:fresh,new_delta:delta,pit_cost:cost}=a;
 if(![n,age,old,fresh,delta,cost].every(Number.isFinite)||!Number.isInteger(n)||n<1||n>100||age<0||cost<0)throw Error('Invalid scenario assumptions');
 const stay=Array.from({length:n},(_,i)=>old*(age+i)).reduce((x,y)=>x+y,0);
 return {evidence:'deterministic_demonstration_simulation',assumptions:a,options:Array.from({length:n},(_,after)=>({pit_after_completed_laps:after,delta_vs_stay_out_s:cost+Array.from({length:after},(_,i)=>old*(age+i)).reduce((x,y)=>x+y,0)+Array.from({length:n-after},(_,i)=>delta+fresh*i).reduce((x,y)=>x+y,0)-stay}))};
}
