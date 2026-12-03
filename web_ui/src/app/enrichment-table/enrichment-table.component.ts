import { Component, Input, ChangeDetectionStrategy } from '@angular/core';
import { EnrichmentResults } from '../enrichment-query/enrichment-result';

@Component({
  selector: 'gpf-enrichment-table',
  templateUrl: './enrichment-table.component.html',
  styleUrls: ['./enrichment-table.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class EnrichmentTableComponent {
  @Input() public enrichmentResults: EnrichmentResults;
}
